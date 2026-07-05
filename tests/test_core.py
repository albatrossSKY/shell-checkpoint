import os
import json
import pytest
from pathlib import Path
from checkpoint.core import CheckpointManager
from checkpoint.utils import find_checkpoint_root

@pytest.fixture
def temp_repo(tmp_path):
    """Fixture to set up an initialized repository in a temp directory."""
    manager = CheckpointManager(tmp_path)
    manager.init_repository()
    return tmp_path, manager

def test_init_repository(tmp_path):
    manager = CheckpointManager(tmp_path)
    assert not manager.initialized
    
    # Init
    res = manager.init_repository()
    assert res is True
    assert manager.initialized
    assert (tmp_path / ".checkpoint").is_dir()
    assert (tmp_path / ".checkpoint" / "store").is_dir()
    assert (tmp_path / ".checkpoint" / "sessions").is_dir()
    assert (tmp_path / ".checkpoint" / "state.json").is_file()
    
    # Init again should return False
    res2 = manager.init_repository()
    assert res2 is False

def test_begin_and_commit(temp_repo):
    tmp_path, manager = temp_repo
    
    # Create test files
    file1 = tmp_path / "file1.txt"
    file1.write_text("Hello World", encoding="utf-8")
    
    subfolder = tmp_path / "subdir"
    subfolder.mkdir()
    file2 = subfolder / "file2.txt"
    file2.write_text("Nested File", encoding="utf-8")
    
    # Begin transaction
    session_id = manager.begin_transaction("First checkpoint")
    assert session_id.startswith("ckpt_")
    
    # Verify metadata and storage
    session_meta_file = tmp_path / ".checkpoint" / "sessions" / session_id / "metadata.json"
    assert session_meta_file.is_file()
    
    with open(session_meta_file, "r", encoding="utf-8") as f:
        meta = json.load(f)
        
    assert meta["id"] == session_id
    assert meta["description"] == "First checkpoint"
    assert "file1.txt" in meta["files"]
    assert "subdir/file2.txt" in meta["files"]
    
    # Commit transaction
    committed_id = manager.commit_transaction()
    assert committed_id == session_id
    
    # Active stack should be empty now
    state = manager._load_state()
    assert len(state["active_sessions"]) == 0

def test_rollback_modification(temp_repo):
    tmp_path, manager = temp_repo
    
    file1 = tmp_path / "file1.txt"
    file1.write_text("Original content", encoding="utf-8")
    
    # Begin
    session_id = manager.begin_transaction("State A")
    
    # Modify file
    file1.write_text("Modified content", encoding="utf-8")
    
    # Rollback
    rolled_id, changes = manager.rollback_transaction()
    assert rolled_id == session_id
    assert "file1.txt" in changes["modified"]
    
    # Content should be restored
    assert file1.read_text(encoding="utf-8") == "Original content"

def test_rollback_deletions_and_additions(temp_repo):
    tmp_path, manager = temp_repo
    
    file_to_delete = tmp_path / "keep.txt"
    file_to_delete.write_text("Important", encoding="utf-8")
    
    # Begin
    session_id = manager.begin_transaction("State A")
    
    # 1. Delete file
    file_to_delete.unlink()
    
    # 2. Add new untracked file
    new_file = tmp_path / "untracked.txt"
    new_file.write_text("I am new", encoding="utf-8")
    
    # Rollback
    rolled_id, changes = manager.rollback_transaction()
    assert rolled_id == session_id
    assert "keep.txt" in changes["restored"]
    assert "untracked.txt" in changes["deleted"]
    
    # Verify files restored/deleted
    assert file_to_delete.is_file()
    assert file_to_delete.read_text(encoding="utf-8") == "Important"
    assert not new_file.exists()

def test_nested_transactions(temp_repo):
    tmp_path, manager = temp_repo
    
    file1 = tmp_path / "file1.txt"
    file1.write_text("Initial", encoding="utf-8")
    
    # Begin session 1
    s1 = manager.begin_transaction("First")
    
    # Modify
    file1.write_text("Modified once", encoding="utf-8")
    
    # Begin session 2 (nested)
    s2 = manager.begin_transaction("Second")
    
    # Modify again
    file1.write_text("Modified twice", encoding="utf-8")
    
    # Rollback second
    rolled2, changes2 = manager.rollback_transaction()
    assert rolled2 == s2
    assert file1.read_text(encoding="utf-8") == "Modified once"
    
    # Rollback first
    rolled1, changes1 = manager.rollback_transaction()
    assert rolled1 == s1
    assert file1.read_text(encoding="utf-8") == "Initial"

def test_diff_engine(temp_repo):
    tmp_path, manager = temp_repo
    
    file1 = tmp_path / "file1.txt"
    file1.write_text("Line 1\nLine 2\nLine 3\n", encoding="utf-8")
    
    # Begin
    session_id = manager.begin_transaction("Base line")
    
    # Edit file
    file1.write_text("Line 1\nLine 2 modified\nLine 3\nLine 4 added\n", encoding="utf-8")
    
    # Get Diff
    diff_data = manager.get_diff()
    assert diff_data["session_id"] == session_id
    assert "file1.txt" in diff_data["modified"]
    
    diff_lines = diff_data["modified"]["file1.txt"].split("\n")
    assert any("Line 2 modified" in line for line in diff_lines)
    assert any("Line 4 added" in line for line in diff_lines)

def test_garbage_collection(temp_repo):
    tmp_path, manager = temp_repo
    
    file1 = tmp_path / "file1.txt"
    file1.write_text("Initial content", encoding="utf-8")
    
    # Begin & Commit Session 1 (inactive because committed)
    s1 = manager.begin_transaction("S1")
    manager.commit_transaction()
    
    # Modify and Begin Session 2 (active)
    file1.write_text("New content", encoding="utf-8")
    s2 = manager.begin_transaction("S2")
    
    # Clean up (S1 should be cleaned since it's committed/inactive)
    deleted_sessions, pruned_files = manager.clean_repository()
    
    assert deleted_sessions == 1
    assert not (tmp_path / ".checkpoint" / "sessions" / s1).exists()
    assert (tmp_path / ".checkpoint" / "sessions" / s2).exists()
