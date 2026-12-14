"""Public tool facade: repository reads execute only in read-only Docker."""
from pathlib import Path

from .repository.state import STATE_COMMANDS, collect_state
from .run_git.git_safety import checked_repo
from .sandbox.docker import run_in_docker


def run_git_command(repo_path: Path, args: list[str]) -> dict:
    """Keep the existing helper interface, but reject arbitrary Git commands."""
    try:
        if tuple(args) not in STATE_COMMANDS:
            raise ValueError('Unsupported repository state command')
        root = checked_repo(repo_path)
        return run_in_docker(root, args, read_only=True)
    except (OSError, ValueError, RuntimeError) as error:
        return {'stdout': '', 'stderr': str(error), 'exit_code': -1}


def repo_state() -> dict:
    repo_path = Path.cwd()
    return collect_state(lambda args: run_git_command(repo_path, args))
