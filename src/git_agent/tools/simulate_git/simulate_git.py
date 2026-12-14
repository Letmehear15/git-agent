import shlex
import shutil
import tempfile
from pathlib import Path
from .utils import validate_command, run_in_docker
from ..run_git.git_safety import checked_repo, git_args, git_environment
import subprocess
import os
import stat


def simulate_git(commands: list[str]) -> dict:
    return simulate_in_repository(commands, Path.cwd())


def simulate_in_repository(commands: list[str], repo_path: Path, *, inspect_copy=None) -> dict:
    """Internal entry point for isolated fixtures; not exposed as an agent tool."""
    try:
        return _simulate_git(commands, repo_path, inspect_copy=inspect_copy)
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as error:
        return {"error": str(error)}


def _simulate_git(commands: list[str], repo_path: Path, *, inspect_copy=None) -> dict:
    if not isinstance(commands, list) or not commands or len(commands) > 5 or not all(isinstance(c, str) for c in commands):
        return {"error": "Provide between 1 and 5 Git commands"}

    parsed_commands = []

    for command in commands:
        try:
            args = shlex.split(command)
        except ValueError as error:
            return {"error": str(error)}

        if not validate_command(args):
            return {
                "error": f"Unsupported Git command: {command}"
            }

        parsed_commands.append(args[1:])

    try:
        repo_path = checked_repo(repo_path)
    except (ValueError, OSError) as error:
        return {"error": str(error), "executed_in_temporary_copy": False}

    with tempfile.TemporaryDirectory() as temp_dir:
        sandbox_repo = Path(temp_dir) / "repo"
        try:
            excluded_paths = safe_copy(repo_path, sandbox_repo)
            checked_repo(sandbox_repo)
        except (ValueError, OSError) as error:
            return {"error": str(error), "executed_in_temporary_copy": False}

        before = run_in_docker(
            sandbox_repo, ["status", "--short"]
        )
        head_before = run_in_docker(
            sandbox_repo, ["rev-parse", "HEAD"]
        )

        if before["exit_code"] != 0 or head_before["exit_code"] != 0:
            return {"error": "Sandbox preflight failed", "status": before, "head": head_before,
                    "executed_in_temporary_copy": False}
        results = []

        for command, args in zip(commands, parsed_commands):
            result = run_in_docker(sandbox_repo, args)

            results.append({
                "command": command,
                **result,
            })

            if result["exit_code"] != 0:
                break

        after = run_in_docker(
            sandbox_repo, ["status", "--short"]
        )
        head_after = run_in_docker(
            sandbox_repo, ["rev-parse", "HEAD"]
        )

        inspection = inspect_copy(sandbox_repo) if inspect_copy is not None else None
        return {
            "commands": results,
            **({"inspected_state": inspection} if inspection is not None else {}),
            "before": before["stdout"],
            "after": after["stdout"],
            "head_before": head_before["stdout"].strip(),
            "head_after": head_after["stdout"].strip(),
            "executed_in_temporary_copy": True,
            "simulation_succeeded": all(r["exit_code"] == 0 for r in results)
                and after["exit_code"] == 0 and head_after["exit_code"] == 0,
            "state_errors": [r for r in (after, head_after) if r["exit_code"] != 0],
            "excluded_paths": excluded_paths,
            "copy_policy": "Only ignored environment/cache directories without index or reachable commit paths are omitted."
        }


def safe_copy(source: Path, destination: Path):
    """Never follow symlinks, including links swapped during copying."""
    source = source.resolve()
    checked_repo(source)
    protected = protected_git_paths(source)
    excluded = set()
    for directory, dirs, files in os.walk(source, followlinks=False):
        for name in list(dirs):
            p = Path(directory) / name
            relative = p.relative_to(source).as_posix()
            if ('.git' not in p.relative_to(source).parts
                    and name in CACHE_DIRECTORIES and not p.is_symlink()
                    and not any(paths_overlap(relative, tracked) for tracked in protected)
                    and git_ignored(source, relative)):
                excluded.add(relative)
                dirs.remove(name)
        for name in dirs + files:
            p = Path(directory) / name
            if p.is_symlink():
                # Absolute links would point outside /repo inside the container.
                target = os.readlink(p)
                if Path(target).is_absolute() or not p.resolve().is_relative_to(source):
                    raise ValueError(f'External symlink is not allowed: {p.relative_to(source)}')
                if p.is_relative_to(source / '.git'):
                    raise ValueError('Symlinks in Git metadata are not supported')
            elif not (p.is_dir() or stat.S_ISREG(p.stat().st_mode)):
                raise ValueError('Special files cannot be copied into the sandbox')

    def copy_regular(src, dst):
        fd = os.open(src, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, 'rb') as stream:
            mode = os.fstat(stream.fileno()).st_mode
            if not stat.S_ISREG(mode):
                raise ValueError('Source changed to a non-regular file')
            with open(dst, 'xb') as output:
                shutil.copyfileobj(stream, output)
            os.chmod(dst, stat.S_IMODE(mode))
        return dst
    def ignore(directory, names):
        return [name for name in names
                if (Path(directory) / name).relative_to(source).as_posix() in excluded]

    shutil.copytree(source, destination, symlinks=True, copy_function=copy_regular, ignore=ignore)
    # Validate again in case symlink targets changed during the copy.
    for directory, dirs, files in os.walk(destination, followlinks=False):
        for name in dirs + files:
            p = Path(directory) / name
            if p.is_symlink() and (Path(os.readlink(p)).is_absolute() or not p.resolve().is_relative_to(destination.resolve())):
                raise ValueError('Unsafe symlink in copied repository')

    return sorted(excluded)


CACHE_DIRECTORIES = {'.venv', 'venv', '__pycache__', '.pytest_cache',
                     '.mypy_cache', '.ruff_cache', '.tox', '.nox'}


def paths_overlap(a, b):
    return a == b or a.startswith(b + '/') or b.startswith(a + '/')


def git_read(source, args, allowed_codes=(0,)):
    result = subprocess.run(git_args(args), cwd=source, env=git_environment(),
                            capture_output=True, stdin=subprocess.DEVNULL, timeout=15)
    if result.returncode not in allowed_codes:
        raise ValueError('Unable to determine safe copy exclusions: ' + os.fsdecode(result.stderr))
    return result


def protected_git_paths(source):
    # Revert/merge/stash may restore paths absent from the current index.
    # Protect every reachable tree (including refs/stash), not just HEAD.
    result = git_read(source, ['ls-files', '--cached', '-z'])
    protected = {os.fsdecode(p) for p in result.stdout.split(b'\0') if p}
    commits = git_read(source, ['rev-list', '--all']).stdout.splitlines()
    head = git_read(source, ['rev-parse', '--verify', '--quiet', 'HEAD'], (0, 1))
    if head.returncode == 0:
        commits.extend(git_read(source, ['rev-list', os.fsdecode(head.stdout).strip()]).stdout.splitlines())
    for commit in set(commits):
        tree = git_read(source, ['ls-tree', '-r', '-z', '--name-only', os.fsdecode(commit)])
        protected.update(os.fsdecode(p) for p in tree.stdout.split(b'\0') if p)
    return protected


def git_ignored(source, relative):
    return git_read(source, ['check-ignore', '--quiet', '--no-index', '--', relative + '/'], (0, 1)).returncode == 0
