import os
import pytest
from click.testing import CliRunner
from checkpoint.cli import cli

@pytest.fixture
def cli_runner():
    return CliRunner()

def test_cli_init(tmp_path, cli_runner):
    # Change working directory to tmp_path for test
    os.chdir(tmp_path)
    
    # 1. Run init
    result = cli_runner.invoke(cli, ["init"])
    assert result.exit_code == 0
    assert "Initialized empty Checkpoint repository" in result.output
    assert (tmp_path / ".checkpoint").is_dir()
    
    # 2. Run init again
    result_again = cli_runner.invoke(cli, ["init"])
    assert result_again.exit_code == 0
    assert "Checkpoint repository already exists" in result_again.output

def test_cli_transaction_flow(tmp_path, cli_runner):
    os.chdir(tmp_path)
    
    # Init
    cli_runner.invoke(cli, ["init"])
    
    # Create test file
    test_file = tmp_path / "test.txt"
    test_file.write_text("Hello", encoding="utf-8")
    
    # Begin Checkpoint 1
    result_begin = cli_runner.invoke(cli, ["begin", "-m", "Initial test file"])
    assert result_begin.exit_code == 0
    assert "Transaction started successfully" in result_begin.output
    
    # Edit file
    test_file.write_text("World", encoding="utf-8")
    
    # Diff
    result_diff = cli_runner.invoke(cli, ["diff"])
    assert result_diff.exit_code == 0
    assert "~ test.txt" in result_diff.output
    
    # List/Status (should show ACTIVE since it hasn't been rolled back yet)
    result_list = cli_runner.invoke(cli, ["list"])
    assert result_list.exit_code == 0
    assert "ACTIVE" in result_list.output
    
    # Rollback
    result_rollback = cli_runner.invoke(cli, ["rollback"])
    assert result_rollback.exit_code == 0
    assert "Rollback successful" in result_rollback.output
    assert test_file.read_text(encoding="utf-8") == "Hello"
    
    # List/Status (should no longer show ACTIVE)
    result_list2 = cli_runner.invoke(cli, ["list"])
    assert result_list2.exit_code == 0
    assert "ACTIVE" not in result_list2.output
    
    # Begin Checkpoint 2 (to test commit)
    cli_runner.invoke(cli, ["begin", "-m", "Second checkpoint"])
    test_file.write_text("Commit testing", encoding="utf-8")
    
    # Commit
    result_commit = cli_runner.invoke(cli, ["commit"])
    assert result_commit.exit_code == 0
    assert "Committed transaction" in result_commit.output
    assert test_file.read_text(encoding="utf-8") == "Commit testing"

def test_cli_run_success_commit(tmp_path, cli_runner):
    os.chdir(tmp_path)
    cli_runner.invoke(cli, ["init"])
    
    test_file = tmp_path / "run_test.txt"
    test_file.write_text("Original", encoding="utf-8")
    
    # Run a command that changes the file and succeeds (exit 0)
    # Using python to write to file to keep it cross-platform
    cmd = f'python -c "import pathlib; pathlib.Path(\'{test_file.name}\').write_text(\'NewContent\')"'
    
    # We pass 'y' to the interactive commit prompt
    result = cli_runner.invoke(cli, ["run", "--", cmd], input="y\n")
    assert result.exit_code == 0
    assert "Command succeeded" in result.output
    assert "Transaction committed" in result.output
    assert test_file.read_text(encoding="utf-8") == "NewContent"

def test_cli_run_failure_rollback(tmp_path, cli_runner):
    os.chdir(tmp_path)
    cli_runner.invoke(cli, ["init"])
    
    test_file = tmp_path / "run_fail.txt"
    test_file.write_text("Original", encoding="utf-8")
    
    # Run a command that modifies the file but fails (exit 1)
    cmd = f'python -c "import pathlib, sys; pathlib.Path(\'{test_file.name}\').write_text(\'FailedContent\'); sys.exit(1)"'
    
    result = cli_runner.invoke(cli, ["run", "--", cmd])
    # The runner exit code should match the command's exit code
    assert result.exit_code == 1
    assert "Command failed" in result.output
    assert "Rolling back changes" in result.output
    
    # File should be rolled back to original content
    assert test_file.read_text(encoding="utf-8") == "Original"
