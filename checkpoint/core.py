import json
import os
import shutil
import difflib
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Tuple, Dict, Any

from checkpoint.utils import find_checkpoint_root, scan_directory
from checkpoint.storage import StorageManager

STATE_FILE = "state.json"

class CheckpointManager:
    def __init__(self, root_path: Path = None):
        try:
            self.root = find_checkpoint_root(root_path)
            self.initialized = True
        except FileNotFoundError:
            self.root = root_path or Path.cwd()
            self.initialized = False
            
        self.checkpoint_dir = self.root / ".checkpoint"
        self.sessions_dir = self.checkpoint_dir / "sessions"
        self.state_file_path = self.checkpoint_dir / STATE_FILE
        self.storage = StorageManager(self.root) if self.initialized else None

    def init_repository(self) -> bool:
        """
        Initializes the .checkpoint directory and state.json.
        Returns True if initialized, False if already initialized.
        """
        if self.initialized:
            return False
            
        self.checkpoint_dir.mkdir(parents=True, exist_ok=True)
        self.sessions_dir.mkdir(parents=True, exist_ok=True)
        
        # Initialize state
        state = {
            "active_sessions": [],
            "last_session": None,
            "created_at": datetime.now(timezone.utc).isoformat()
        }
        
        with open(self.state_file_path, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=4)
            
        # Automatically add .checkpoint/ to .gitignore if .gitignore exists
        gitignore_path = self.root / ".gitignore"
        if gitignore_path.is_file():
            with open(gitignore_path, "r+", encoding="utf-8") as f:
                content = f.read()
                if ".checkpoint/" not in content:
                    f.seek(0, os.SEEK_END)
                    # Add newlines if needed
                    if content and not content.endswith("\n"):
                        f.write("\n")
                    f.write("# Shell Checkpoint state store\n.checkpoint/\n")
                    
        self.storage = StorageManager(self.root)
        self.initialized = True
        return True

    def _load_state(self) -> Dict[str, Any]:
        if not self.initialized:
            raise FileNotFoundError("Checkpoint repository not initialized. Run 'checkpoint init' first.")
        with open(self.state_file_path, "r", encoding="utf-8") as f:
            return json.load(f)

    def _save_state(self, state: Dict[str, Any]):
        with open(self.state_file_path, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=4)

    def begin_transaction(self, description: str = "") -> str:
        """
        Starts a transaction. Scans all files, stores them, and saves the metadata.
        Returns the session ID.
        """
        state = self._load_state()
        
        # Generate session ID based on timestamp
        timestamp = datetime.now()
        session_id = f"ckpt_{timestamp.strftime('%Y%m%d_%H%M%S')}"
        
        # Avoid collisons (e.g. if run twice in the same second)
        counter = 1
        original_session_id = session_id
        while (self.sessions_dir / session_id).exists():
            session_id = f"{original_session_id}_{counter}"
            counter += 1
            
        session_path = self.sessions_dir / session_id
        session_path.mkdir(parents=True, exist_ok=True)
        
        # Scan directory files
        files_to_track = scan_directory(self.root)
        files_metadata = {}
        
        for rel_path in files_to_track:
            abs_path = self.root / rel_path
            stat = abs_path.stat()
            # Store the file content in the storage engine
            file_hash = self.storage.store_file(abs_path)
            
            files_metadata[str(rel_path).replace("\\", "/")] = {
                "hash": file_hash,
                "size": stat.st_size,
                "mtime": stat.st_mtime
            }
            
        metadata = {
            "id": session_id,
            "timestamp": timestamp.isoformat(),
            "description": description,
            "files": files_metadata
        }
        
        with open(session_path / "metadata.json", "w", encoding="utf-8") as f:
            json.dump(metadata, f, indent=4)
            
        # Update repository state stack
        state["active_sessions"].append(session_id)
        state["last_session"] = session_id
        self._save_state(state)
        
        return session_id

    def commit_transaction(self, session_id: Optional[str] = None) -> str:
        """
        Commits a transaction by popping it from the active session stack.
        Returns the committed session ID.
        """
        state = self._load_state()
        active_stack = state["active_sessions"]
        
        if not active_stack:
            raise ValueError("No active transactions to commit.")
            
        if session_id is None:
            # Commit the latest active session
            committed_id = active_stack.pop()
        else:
            if session_id not in active_stack:
                raise ValueError(f"Session '{session_id}' is not an active transaction.")
            # Commit this session and all nested sessions inside it
            idx = active_stack.index(session_id)
            committed_id = active_stack[idx]
            active_stack = active_stack[:idx]
            
        state["active_sessions"] = active_stack
        self._save_state(state)
        return committed_id

    def rollback_transaction(self, session_id: Optional[str] = None) -> Tuple[str, Dict[str, list[str]]]:
        """
        Rolls back the repository state to the snapshot taken at the start of the session.
        Returns a tuple of (rolled_back_session_id, changes_made_dict).
        """
        state = self._load_state()
        active_stack = state["active_sessions"]
        
        if not active_stack:
            raise ValueError("No active transactions to rollback.")
            
        if session_id is None:
            target_id = active_stack[-1]
        else:
            if session_id not in active_stack:
                raise ValueError(f"Session '{session_id}' is not an active transaction.")
            target_id = session_id
            
        # Read target session metadata
        session_path = self.sessions_dir / target_id
        metadata_file = session_path / "metadata.json"
        if not metadata_file.is_file():
            raise FileNotFoundError(f"Metadata file for session '{target_id}' is missing.")
            
        with open(metadata_file, "r", encoding="utf-8") as f:
            metadata = json.load(f)
            
        snapshot_files = metadata.get("files", {})
        
        # Scan current directory state
        current_files = scan_directory(self.root)
        current_files_set = {str(f).replace("\\", "/") for f in current_files}
        snapshot_files_set = set(snapshot_files.keys())
        
        restored = []
        deleted = []
        modified = []
        
        # 1. Delete files that are in current directory but not in snapshot
        for rel_path_str in current_files_set - snapshot_files_set:
            abs_path = self.root / rel_path_str
            if abs_path.is_file():
                abs_path.unlink()
                deleted.append(rel_path_str)
                
        # 2. Restore/modify files that are in snapshot
        for rel_path_str in snapshot_files_set:
            abs_path = self.root / rel_path_str
            snapshot_info = snapshot_files[rel_path_str]
            file_hash = snapshot_info["hash"]
            
            if rel_path_str not in current_files_set:
                # File was deleted in workspace, restore it
                self.storage.restore_file(file_hash, abs_path)
                restored.append(rel_path_str)
            else:
                # File exists, check if modified
                stat = abs_path.stat()
                is_different = False
                
                # Fast check using size and mtime
                if stat.st_size != snapshot_info["size"] or stat.st_mtime != snapshot_info["mtime"]:
                    # Verify with SHA-256 hash to avoid false positives
                    curr_hash = self.storage.compute_hash(abs_path)
                    if curr_hash != file_hash:
                        is_different = True
                        
                if is_different:
                    self.storage.restore_file(file_hash, abs_path)
                    modified.append(rel_path_str)
                    
        # Update stack: pop target_id and any nested sessions above it
        idx = active_stack.index(target_id)
        active_stack = active_stack[:idx]
        
        state["active_sessions"] = active_stack
        self._save_state(state)
        
        changes = {
            "restored": restored,
            "deleted": deleted,
            "modified": modified
        }
        
        return target_id, changes

    def get_diff(self, session_id: Optional[str] = None) -> Dict[str, Any]:
        """
        Computes differences between the current directory state and the specified session.
        Returns a dict of added, deleted, and modified files (with their unified diffs).
        """
        state = self._load_state()
        active_stack = state["active_sessions"]
        
        if session_id is None:
            if not active_stack:
                raise ValueError("No active transaction.")
            session_id = active_stack[-1]
            
        session_path = self.sessions_dir / session_id
        metadata_file = session_path / "metadata.json"
        if not metadata_file.is_file():
            raise FileNotFoundError(f"Metadata file for session '{session_id}' is missing.")
            
        with open(metadata_file, "r", encoding="utf-8") as f:
            metadata = json.load(f)
            
        snapshot_files = metadata.get("files", {})
        
        current_files = scan_directory(self.root)
        current_files_set = {str(f).replace("\\", "/") for f in current_files}
        snapshot_files_set = set(snapshot_files.keys())
        
        added = sorted(list(current_files_set - snapshot_files_set))
        deleted = sorted(list(snapshot_files_set - current_files_set))
        modified_diffs = {}
        
        # Check modified files
        for rel_path_str in snapshot_files_set & current_files_set:
            abs_path = self.root / rel_path_str
            snapshot_info = snapshot_files[rel_path_str]
            file_hash = snapshot_info["hash"]
            
            stat = abs_path.stat()
            is_different = False
            
            if stat.st_size != snapshot_info["size"] or stat.st_mtime != snapshot_info["mtime"]:
                curr_hash = self.storage.compute_hash(abs_path)
                if curr_hash != file_hash:
                    is_different = True
                    
            if is_different:
                # Generate diff
                stored_file_path = self.storage.get_file_path(file_hash)
                
                try:
                    with open(stored_file_path, "r", encoding="utf-8", errors="replace") as f_stored:
                        stored_lines = f_stored.readlines()
                    with open(abs_path, "r", encoding="utf-8", errors="replace") as f_current:
                        current_lines = f_current.readlines()
                        
                    diff_gen = difflib.unified_diff(
                        stored_lines,
                        current_lines,
                        fromfile=f"a/{rel_path_str}",
                        tofile=f"b/{rel_path_str}",
                        lineterm=""
                    )
                    diff_text = "\n".join(diff_gen)
                    if diff_text:
                        modified_diffs[rel_path_str] = diff_text
                except Exception as e:
                    modified_diffs[rel_path_str] = f"Binary file or diff error: {str(e)}"
                    
        return {
            "session_id": session_id,
            "description": metadata.get("description", ""),
            "timestamp": metadata.get("timestamp", ""),
            "added": added,
            "deleted": deleted,
            "modified": modified_diffs
        }

    def list_sessions(self) -> list[Dict[str, Any]]:
        """
        Lists all sessions stored in the repository.
        """
        if not self.initialized:
            return []
            
        state = self._load_state()
        active_stack = state.get("active_sessions", [])
        
        sessions = []
        if not self.sessions_dir.exists():
            return []
            
        for path in self.sessions_dir.iterdir():
            if not path.is_dir():
                continue
            metadata_file = path / "metadata.json"
            if not metadata_file.is_file():
                continue
                
            try:
                with open(metadata_file, "r", encoding="utf-8") as f:
                    meta = json.load(f)
                meta["active"] = meta["id"] in active_stack
                meta["file_count"] = len(meta.get("files", {}))
                # Remove file details to keep listing clean
                meta.pop("files", None)
                sessions.append(meta)
            except Exception:
                pass
                
        # Sort sessions by timestamp descending (newest first)
        return sorted(sessions, key=lambda x: x.get("timestamp", ""), reverse=True)

    def clean_repository(self) -> Tuple[int, int]:
        """
        Deletes finished/inactive session folders and runs garbage collection on storage.
        Returns a tuple of (deleted_sessions_count, pruned_files_count).
        """
        state = self._load_state()
        active_stack = set(state["active_sessions"])
        
        deleted_sessions = 0
        if self.sessions_dir.exists():
            for session_dir in self.sessions_dir.iterdir():
                if session_dir.is_dir() and session_dir.name not in active_stack:
                    shutil.rmtree(session_dir)
                    deleted_sessions += 1
                    
        # Collect active hashes across remaining active sessions
        active_hashes = set()
        for session_id in active_stack:
            metadata_file = self.sessions_dir / session_id / "metadata.json"
            if metadata_file.is_file():
                try:
                    with open(metadata_file, "r", encoding="utf-8") as f:
                        meta = json.load(f)
                    for file_info in meta.get("files", {}).values():
                        active_hashes.add(file_info["hash"])
                except Exception:
                    pass
                    
        pruned_files = self.storage.prune_orphaned_files(active_hashes)
        return deleted_sessions, pruned_files
