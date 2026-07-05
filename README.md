# Checkpoint 🛡️

[![CI](https://github.com/username/checkpoint/actions/workflows/ci.yml/badge.svg)](https://github.com/username/checkpoint/actions)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python Version](https://img.shields.io/badge/python-3.9%20%7C%203.10%20%7C%203.11%20%7C%203.12-blue.svg)](https://www.python.org/)

**Database-style ACID transactions for your terminal.** 

`checkpoint` is a lightweight, blazing-fast CLI tool that snapshots your workspace directory so you can run experimental commands, install package dependencies, or modify system files, and instantly **rollback** to safety if anything breaks.

---

## 🚀 Key Features

*   **Zero-Config & Content-Addressable Storage (CAS):** Powered by an internal database structure similar to Git. Files are stored by their SHA-256 hash. If files don't change between checkpoints, they take up zero extra disk space!
*   **Automatic Protective Runs (`checkpoint run`):** Run any shell command protected by a transaction. If the command fails, `checkpoint` automatically rolls back the entire directory to its pre-run state.
*   **Nested Transactions:** Supports stacked transactions (savepoints). You can nesting `checkpoint begin` sessions and roll back step-by-step.
*   **Deep Diff Visualization:** View unified diffs of file changes since your transaction started directly in your terminal with rich syntax highlighting.
*   **Smart Ignoring:** Automatically respects your `.gitignore` and `.checkpointignore` to prevent backing up large node modules, virtual environments, or compiled caches.

---

## 📦 Installation

Install directly from source:

```bash
git clone https://github.com/username/checkpoint-cli.git
cd checkpoint-cli
pip install .
```

*(PyPI release coming soon)*

---

## 🏁 Quick Start

### 1. Initialize Checkpoint
Start by initializing the repository in your project root:

```bash
$ checkpoint init
Success: Initialized empty Checkpoint repository in /path/to/project/.checkpoint
```

### 2. Guarding Your Work Manually
Create a checkpoint before making risky manual changes:

```bash
# 1. Start a transaction
$ checkpoint begin -m "Risky npm configuration edit"
🛡️ Checkpoint Begin
------------------
Transaction started successfully!
Session ID: ckpt_20260704_184549
Description: 'Risky npm configuration edit'

# 2. Modify files, break things, delete items...
$ rm src/config.json && echo "broken" > index.js

# 3. Inspect what changed
$ checkpoint diff
Comparing workspace to session ckpt_20260704_184549

Deleted files:
  - src/config.json

Modified files:
  ~ index.js
@@ -1,3 +1,1 @@
-console.log("working");
+broken

# 4. Rollback to safety!
$ checkpoint rollback
Rollback successful! Restored project state to ckpt_20260704_184549.
```

### 3. Guarding Commands Automatically (`checkpoint run`)
You can wrap any CLI execution with automated protection. If the command fails (returns non-zero exit code), it is rolled back instantly:

```bash
# This command fails because setup.py is broken
$ checkpoint run -- python setup.py install

Starting run protection for: python setup.py install
Checkpoint ckpt_20260704_185201 created.
Executing command...

... compilation errors ...

Command failed (Exit code: 1). Rolling back changes...
Rollback completed. Filesystem state restored to before run.
```

---

## 🛠️ Command Reference

| Command | Description |
| :--- | :--- |
| `checkpoint init` | Initializes a checkpoint environment in the current directory. |
| `checkpoint begin [-m "msg"]` | Starts a transaction session (pushes onto the stack). |
| `checkpoint commit [session_id]` | Commits and closes the transaction, preserving the filesystem changes. |
| `checkpoint rollback [session_id]` | Reverts the workspace to the state at the start of the transaction. |
| `checkpoint diff [session_id]` | Shows file-level changes and unified line diffs of modified files. |
| `checkpoint list` / `status` | Shows the active transaction stack and full historical list. |
| `checkpoint gc` | Deletes inactive session backups to free up disk space. |

---

## 🧠 How it Works

When you run `checkpoint begin`:
1.  **Scan:** It scans the current workspace recursively (skipping `.git`, `node_modules`, and anything matching `.checkpointignore`).
2.  **Snapshot:** For each file, it computes a SHA-256 hash.
3.  **Deduplicate:** If the hash isn't in `.checkpoint/store/`, it copies the file content there. This guarantees you never save duplicate file contents.
4.  **Meta:** It logs file metadata (relative path, size, mtime, hash) into `.checkpoint/sessions/<session_id>/metadata.json`.

During `checkpoint rollback`:
1.  It compares the current filesystem against the session's metadata.
2.  It deletes any newly created files.
3.  It copies modified or deleted files back from the `.checkpoint/store/` directory to their correct path.

---

## 📝 License

Distributed under the MIT License. See [LICENSE](LICENSE) for more details.
