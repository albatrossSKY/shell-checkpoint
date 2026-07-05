import sys
import subprocess
import click
from datetime import datetime
from pathlib import Path
from rich.console import Console
from rich.table import Table
from rich.syntax import Syntax
from rich.panel import Panel

from checkpoint.core import CheckpointManager

console = Console()

def get_manager(ctx) -> CheckpointManager:
    """Helper to retrieve the manager from context."""
    return ctx.obj["manager"]

@click.group()
@click.option("--repo-dir", "-d", type=click.Path(exists=True, file_okay=False, path_type=Path), default=None,
              help="Directory of the checkpoint repository (defaults to current dir).")
@click.pass_context
def cli(ctx, repo_dir):
    """🛡️ Checkpoint: Database-style transactions for your shell."""
    ctx.ensure_object(dict)
    ctx.obj["manager"] = CheckpointManager(repo_dir)

@cli.command()
@click.pass_context
def init(ctx):
    """Initialize a checkpoint repository in the current directory."""
    manager = get_manager(ctx)
    if manager.init_repository():
        console.print(f"[bold green]Success:[/bold green] Initialized empty Checkpoint repository in {manager.checkpoint_dir}")
        console.print("Added `.checkpoint/` to `.gitignore`.")
    else:
        console.print(f"[yellow]Info:[/yellow] Checkpoint repository already exists in {manager.root}")

@cli.command()
@click.option("--message", "-m", default="", help="Description of the checkpoint state.")
@click.pass_context
def begin(ctx, message):
    """Start a new checkpoint transaction."""
    manager = get_manager(ctx)
    if not manager.initialized:
        console.print("[bold red]Error:[/bold red] Not a checkpoint repository. Run `checkpoint init` first.", err=True)
        sys.exit(1)
        
    try:
        session_id = manager.begin_transaction(message)
        console.print(Panel(
            f"[bold green]Transaction started successfully![/bold green]\n"
            f"Session ID: [bold cyan]{session_id}[/bold cyan]\n"
            f"Description: '{message}'",
            title="🛡️ Checkpoint Begin",
            expand=False
        ))
    except Exception as e:
        console.print(f"[bold red]Error starting transaction:[/bold red] {e}", err=True)
        sys.exit(1)

@cli.command()
@click.argument("session_id", required=False)
@click.pass_context
def commit(ctx, session_id):
    """Finalize/Close an active transaction."""
    manager = get_manager(ctx)
    try:
        committed_id = manager.commit_transaction(session_id)
        console.print(f"[bold green]Success:[/bold green] Committed transaction [bold cyan]{committed_id}[/bold cyan]. State is saved.")
    except Exception as e:
        console.print(f"[bold red]Error committing transaction:[/bold red] {e}", err=True)
        sys.exit(1)

@cli.command()
@click.argument("session_id", required=False)
@click.pass_context
def rollback(ctx, session_id):
    """Rollback changes to an active checkpoint state."""
    manager = get_manager(ctx)
    try:
        target_id, changes = manager.rollback_transaction(session_id)
        
        console.print(f"[bold green]Rollback successful![/bold green] Restored project state to [bold cyan]{target_id}[/bold cyan].\n")
        
        # Display changes
        if changes["restored"]:
            console.print("[bold green]Restored missing files:[/bold green]")
            for f in changes["restored"]:
                console.print(f"  [green]+[/green] {f}")
                
        if changes["modified"]:
            console.print("[bold yellow]Reverted modified files:[/bold yellow]")
            for f in changes["modified"]:
                console.print(f"  [yellow]~[/yellow] {f}")
                
        if changes["deleted"]:
            console.print("[bold red]Deleted untracked files:[/bold red]")
            for f in changes["deleted"]:
                console.print(f"  [red]-[/red] {f}")
                
        if not any(changes.values()):
            console.print("[dim]No changes were necessary (filesystem matches checkpoint).[/dim]")
            
    except Exception as e:
        console.print(f"[bold red]Error running rollback:[/bold red] {e}", err=True)
        sys.exit(1)

@cli.command(name="list")
@click.pass_context
def list_sessions(ctx):
    """List recent checkpoints and transaction status."""
    manager = get_manager(ctx)
    sessions = manager.list_sessions()
    
    if not sessions:
        console.print("[dim]No checkpoints found. Start one with `checkpoint begin`.[/dim]")
        return
        
    table = Table(title="🛡️ Checkpoint Transaction History", show_header=True, header_style="bold magenta")
    table.add_column("Session ID", style="cyan", no_wrap=True)
    table.add_column("Status", no_wrap=True)
    table.add_column("Created At", style="green", no_wrap=True)
    table.add_column("Files", justify="right", style="blue")
    table.add_column("Description", style="white")
    
    for s in sessions:
        status = "[bold green]ACTIVE[/bold green]" if s["active"] else "[dim]COMMITTED[/dim]"
        # Format ISO timestamp to more readable format
        try:
            dt = datetime.fromisoformat(s["timestamp"])
            created_str = dt.strftime("%Y-%m-%d %H:%M:%S")
        except:
            created_str = s["timestamp"]
            
        table.add_row(
            s["id"],
            status,
            created_str,
            str(s["file_count"]),
            s["description"] or "[dim]No description[/dim]"
        )
        
    console.print(table)

@cli.command()
@click.pass_context
def status(ctx):
    """Alias for list."""
    ctx.invoke(list_sessions)

@cli.command()
@click.argument("session_id", required=False)
@click.pass_context
def diff(ctx, session_id):
    """Show differences between the workspace and a checkpoint."""
    manager = get_manager(ctx)
    try:
        diff_data = manager.get_diff(session_id)
        
        target_id = diff_data["session_id"]
        console.print(f"[bold]Comparing workspace to session [cyan]{target_id}[/cyan][/bold] ({diff_data['description'] or 'No description'})\n")
        
        has_changes = False
        
        if diff_data["added"]:
            has_changes = True
            console.print("[bold green]Added files:[/bold green]")
            for f in diff_data["added"]:
                console.print(f"  [green]+ {f}[/green]")
            console.print()
            
        if diff_data["deleted"]:
            has_changes = True
            console.print("[bold red]Deleted files:[/bold red]")
            for f in diff_data["deleted"]:
                console.print(f"  [red]- {f}[/red]")
            console.print()
            
        if diff_data["modified"]:
            has_changes = True
            console.print("[bold yellow]Modified files:[/bold yellow]")
            for f, diff_text in diff_data["modified"].items():
                console.print(f"  [yellow]~ {f}[/yellow]")
                if diff_text.startswith("Binary"):
                    console.print(f"    [dim]{diff_text}[/dim]")
                else:
                    # Syntax highlight using rich
                    syntax = Syntax(diff_text, "diff", theme="monokai", background_color="default")
                    console.print(syntax)
                    console.print()
                    
        if not has_changes:
            console.print("[green]✓ No differences found. Workspace is clean relative to checkpoint.[/green]")
            
    except Exception as e:
        console.print(f"[bold red]Error getting diff:[/bold red] {e}", err=True)
        sys.exit(1)

@cli.command()
@click.pass_context
def gc(ctx):
    """Garbage collect inactive files and sessions to free up space."""
    manager = get_manager(ctx)
    try:
        deleted_sessions, pruned_files = manager.clean_repository()
        console.print(
            f"[bold green]Garbage collection finished successfully![/bold green]\n"
            f"  - Deleted inactive sessions: [bold cyan]{deleted_sessions}[/bold cyan]\n"
            f"  - Pruned orphaned files: [bold cyan]{pruned_files}[/bold cyan]"
        )
    except Exception as e:
        console.print(f"[bold red]Error running garbage collection:[/bold red] {e}", err=True)
        sys.exit(1)

@cli.command(context_settings=dict(ignore_unknown_options=True))
@click.argument("cmd_args", nargs=-1, required=True)
@click.option("--auto-commit", "-y", is_flag=True, help="Automatically commit transaction on command success (no interactive prompt).")
@click.pass_context
def run(ctx, cmd_args, auto_commit):
    """
    Run an experimental command with transactional protection.
    Creates a temporary checkpoint, runs the command, and rolls back if it fails.
    """
    manager = get_manager(ctx)
    if not manager.initialized:
        console.print("[bold red]Error:[/bold red] Not a checkpoint repository. Run `checkpoint init` first.", err=True)
        sys.exit(1)
        
    full_cmd = " ".join(cmd_args)
    console.print(f"[bold]Starting transactional run protection for:[/bold] [magenta]{full_cmd}[/magenta]\n")
    
    # 1. Start Checkpoint
    try:
        session_id = manager.begin_transaction(f"Auto-checkpoint for: {full_cmd}")
        console.print(f"Checkpoint [bold cyan]{session_id}[/bold cyan] created.")
    except Exception as e:
        console.print(f"[bold red]Failed to create checkpoint:[/bold red] {e}", err=True)
        sys.exit(1)
        
    # 2. Execute Command
    console.print("[bold yellow]Executing command...[/bold yellow]\n")
    try:
        # Run using user's default shell
        result = subprocess.run(full_cmd, shell=True)
        exit_code = result.returncode
    except KeyboardInterrupt:
        console.print("\n[yellow]Execution interrupted by user.[/yellow]")
        exit_code = 130
        
    # 3. Handle result
    if exit_code != 0:
        console.print(f"\n[bold red]Command failed (Exit code: {exit_code}).[/bold red] Rolling back changes...")
        try:
            manager.rollback_transaction(session_id)
            console.print("[bold green]Rollback completed. Filesystem state restored to before run.[/bold green]")
        except Exception as rollback_err:
            console.print(f"[bold red]Critical error during rollback:[/bold red] {rollback_err}", err=True)
        sys.exit(exit_code)
    else:
        console.print(f"\n[bold green]Command succeeded (Exit code: 0).[/bold green]")
        
        # Decide whether to commit or rollback
        if auto_commit:
            commit_now = True
        else:
            commit_now = click.confirm("Commit these changes?", default=True)
            
        if commit_now:
            try:
                manager.commit_transaction(session_id)
                console.print(f"[bold green]Transaction committed.[/bold green] Session ID: [cyan]{session_id}[/cyan]")
            except Exception as commit_err:
                console.print(f"[bold red]Failed to commit transaction:[/bold red] {commit_err}", err=True)
        else:
            console.print("[bold yellow]Rolling back changes as requested...[/bold yellow]")
            try:
                manager.rollback_transaction(session_id)
                console.print("[bold green]Rollback completed. Filesystem state restored.[/bold green]")
            except Exception as rollback_err:
                console.print(f"[bold red]Critical error during rollback:[/bold red] {rollback_err}", err=True)

def main():
    # Make click group accessible from python setup entry points
    cli(obj={})

if __name__ == "__main__":
    main()
