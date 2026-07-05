import os
from pathlib import Path
import pathspec

DEFAULT_IGNORES = [
    ".git/",
    ".checkpoint/",
    "node_modules/",
    "venv/",
    ".venv/",
    "__pycache__/",
    ".pytest_cache/",
    ".idea/",
    ".vscode/",
    "build/",
    "dist/",
    "*.pyc",
    "*.pyo",
    "*.pyd",
    ".DS_Store",
]

def find_checkpoint_root(start_path: Path = None) -> Path:
    """
    Search upwards from start_path to find a directory containing '.checkpoint/'.
    Returns the path to the root, or raises FileNotFoundError if not found.
    """
    if start_path is None:
        start_path = Path.cwd()
    
    current = start_path.resolve()
    for parent in [current] + list(current.parents):
        if (parent / ".checkpoint").is_dir():
            return parent
    raise FileNotFoundError("Not a checkpoint repository (or any of the parent directories): .checkpoint")

def load_ignore_spec(root_path: Path) -> pathspec.PathSpec:
    """
    Load ignore patterns from DEFAULT_IGNORES and optional .checkpointignore / .gitignore.
    Returns a PathSpec object for matching.
    """
    patterns = list(DEFAULT_IGNORES)
    
    # Read .checkpointignore if exists
    checkpointignore = root_path / ".checkpointignore"
    if checkpointignore.is_file():
        with open(checkpointignore, "r", encoding="utf-8") as f:
            patterns.extend(f.read().splitlines())
    else:
        # Fallback to .gitignore if .checkpointignore is not present
        gitignore = root_path / ".gitignore"
        if gitignore.is_file():
            with open(gitignore, "r", encoding="utf-8") as f:
                # We filter out gitignore lines that are comments or empty
                lines = f.read().splitlines()
                patterns.extend([line for line in lines if line.strip() and not line.strip().startswith("#")])
                
    return pathspec.PathSpec.from_lines("gitwildmatch", patterns)

def scan_directory(root_path: Path) -> list[Path]:
    """
    Recursively scan the directory under root_path, excluding files that match the ignore spec.
    Returns a list of Path objects relative to root_path.
    """
    ignore_spec = load_ignore_spec(root_path)
    tracked_files = []
    
    for dirpath, dirnames, filenames in os.walk(root_path):
        dirpath_path = Path(dirpath)
        
        # Prune ignored directories in-place to prevent os.walk from entering them
        # pathspec expects relative paths with trailing slashes for directories to match rules like 'node_modules/'
        relative_dir = dirpath_path.relative_to(root_path)
        
        # We need to filter dirnames in-place
        for d in list(dirnames):
            rel_d_str = str(relative_dir / d).replace("\\", "/") + "/"
            if ignore_spec.match_file(rel_d_str):
                dirnames.remove(d)
                
        for f in filenames:
            rel_f_path = relative_dir / f
            rel_f_str = str(rel_f_path).replace("\\", "/")
            if not ignore_spec.match_file(rel_f_str):
                tracked_files.append(rel_f_path)
                
    return sorted(tracked_files)
