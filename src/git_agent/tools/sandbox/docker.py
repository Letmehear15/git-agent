"""Shared isolated Git execution; only temporary copies may be writable."""
import os
import subprocess
import uuid
from pathlib import Path

from ..run_git.git_safety import SAFE_OPTIONS
from .lifecycle import remove_container


def run_in_docker(sandbox_repo: Path, args: list[str], *, read_only: bool = False) -> dict:
    sandbox_repo = sandbox_repo.resolve()
    if ',' in str(sandbox_repo):
        raise ValueError('Repository paths containing commas are not supported by the Docker mount policy')
    name = 'git-agent-' + uuid.uuid4().hex
    if args[0] == 'diff':
        args = ['diff', '--no-ext-diff', '--no-textconv', *args[1:]]
    command = [
        'docker', 'run', '--rm', '--pull', 'never', '--name', name,
        '--network', 'none', '--memory', '256m', '--cpus', '1',
        '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges', '--read-only',
        '--user', f'{os.getuid()}:{os.getgid()}', '--pids-limit', '64',
        '--tmpfs', '/tmp:rw,noexec,nosuid,size=16m',
        '--mount', f'type=bind,source={sandbox_repo},target=/repo' + (',readonly' if read_only else ''),
        '--workdir', '/repo', '--entrypoint', 'git',
        '--env', 'GIT_OPTIONAL_LOCKS=0',
        '--env', 'GIT_CONFIG_NOSYSTEM=1', '--env', 'GIT_CONFIG_GLOBAL=/dev/null',
        '--env', 'GIT_TERMINAL_PROMPT=0', '--env', 'GIT_NO_REPLACE_OBJECTS=1',
        '--env', 'GIT_EDITOR=false', '--env', 'GIT_SEQUENCE_EDITOR=false',
        'git-agent-sandbox', *SAFE_OPTIONS, *args,
    ]
    try:
        p = subprocess.run(command, capture_output=True, text=True,
                           stdin=subprocess.DEVNULL, timeout=15)
        result = {'stdout': p.stdout, 'stderr': p.stderr, 'exit_code': p.returncode}
    except (subprocess.TimeoutExpired, OSError) as error:
        result = {'stdout': '', 'stderr': str(error), 'exit_code': -1}
    finally:
        remove_container(name)
    return result
