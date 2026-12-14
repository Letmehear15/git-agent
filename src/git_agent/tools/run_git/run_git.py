import shlex
import subprocess
from pathlib import Path
import typer
from ..simulate_git.utils import validate_command
from .git_safety import checked_repo, git_args, git_environment


def run_git(command: str) -> dict:
    if not isinstance(command, str):
        return {'error': 'Command must be a string', 'executed': False}
    try:
        args = shlex.split(command)
        if args and args[0] != 'git':
            args.insert(0, 'git')
    except ValueError as error:
        return {'error': str(error), 'executed': False}
    if not validate_command(args):
        return {'error': 'Unsupported Git command', 'executed': False}
    try:
        root = checked_repo(Path.cwd())
        confirmed = typer.confirm(f"\nExecute '{shlex.join(args)}' in the REAL repository {root}?", default=False)
        if not confirmed:
            return {'command': command, 'error': 'User declined execution', 'executed': False}
        # Recheck after confirmation; config may have changed while prompting.
        checked_repo(root)
        result = subprocess.run(git_args(args[1:]), cwd=root, env=git_environment(),
                                capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=15)
    except (typer.Abort, EOFError):
        return {'error': 'User declined execution', 'executed': False}
    except subprocess.TimeoutExpired:
        return {'error': 'Git timed out; partial changes are possible. Inspect the repository before retrying.',
                'executed': True, 'timed_out': True}
    except (ValueError, OSError) as error:
        return {'error': str(error), 'executed': False}
    return {'command': command, 'stdout': result.stdout, 'stderr': result.stderr,
            'exit_code': result.returncode, 'executed': True}
