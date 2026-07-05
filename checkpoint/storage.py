import hashlib
import shutil
from pathlib import Path

class StorageManager:
    """
    Manages a content-addressable storage store under '.checkpoint/store/'.
    Files are stored by their SHA-256 hash to prevent duplication and save space.
    """
    def __init__(self, checkpoint_root: Path):
        self.root = checkpoint_root
        self.store_dir = checkpoint_root / ".checkpoint" / "store"
        self.store_dir.mkdir(parents=True, exist_ok=True)
        
    def _get_path_for_hash(self, sha256_hash: str) -> Path:
        """
        Returns the path in the store for the given hash.
        Uses the first 2 characters as a subfolder to distribute files.
        """
        prefix = sha256_hash[:2]
        rest = sha256_hash[2:]
        return self.store_dir / prefix / rest

    def compute_hash(self, file_path: Path) -> str:
        """
        Computes the SHA-256 hash of a file.
        """
        sha256 = hashlib.sha256()
        with open(file_path, "rb") as f:
            while chunk := f.read(8192):
                sha256.update(chunk)
        return sha256.hexdigest()

    def store_file(self, file_path: Path) -> str:
        """
        Stores a file in the content-addressable store.
        Returns the computed SHA-256 hash.
        """
        if not file_path.is_file():
            raise FileNotFoundError(f"File not found: {file_path}")
            
        sha256_hash = self.compute_hash(file_path)
        dest_path = self._get_path_for_hash(sha256_hash)
        
        if not dest_path.is_file():
            dest_path.parent.mkdir(parents=True, exist_ok=True)
            # Copy file, retaining metadata (like permissions)
            shutil.copy2(file_path, dest_path)
            
        return sha256_hash

    def restore_file(self, sha256_hash: str, destination_path: Path):
        """
        Restores a file from the store to the destination path.
        """
        src_path = self._get_path_for_hash(sha256_hash)
        if not src_path.is_file():
            raise KeyError(f"Hash {sha256_hash} not found in storage.")
            
        destination_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_path, destination_path)

    def has_file(self, sha256_hash: str) -> bool:
        """
        Checks if a file exists in the store.
        """
        return self._get_path_for_hash(sha256_hash).is_file()

    def get_file_path(self, sha256_hash: str) -> Path:
        """
        Returns the absolute path to the stored file.
        """
        path = self._get_path_for_hash(sha256_hash)
        if not path.is_file():
            raise KeyError(f"Hash {sha256_hash} not found in storage.")
        return path
        
    def prune_orphaned_files(self, active_hashes: set[str]) -> int:
        """
        Removes files from the store that are not referenced in active_hashes.
        Returns the number of deleted files.
        """
        deleted_count = 0
        if not self.store_dir.exists():
            return 0
            
        # Walk through the prefix subfolders
        for prefix_dir in self.store_dir.iterdir():
            if not prefix_dir.is_dir() or len(prefix_dir.name) != 2:
                continue
                
            for file_path in prefix_dir.iterdir():
                if not file_path.is_file():
                    continue
                file_hash = prefix_dir.name + file_path.name
                if file_hash not in active_hashes:
                    file_path.unlink()
                    deleted_count += 1
            
            # Clean up empty prefix directories
            try:
                prefix_dir.rmdir()
            except OSError:
                pass # Directory is not empty
                
        return deleted_count
