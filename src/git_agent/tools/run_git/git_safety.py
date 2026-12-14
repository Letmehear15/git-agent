"""Conservative host Git policy: inspect configuration before running Git."""
import configparser
import os
from pathlib import Path
import stat

SAFE_OPTIONS = ['-c', 'core.hooksPath=/dev/null', '-c', 'core.fsmonitor=false',
                '-c', 'core.pager=cat', '-c', 'log.showSignature=false',
                '-c', 'core.attributesFile=/dev/null']


def git_environment():
    # Do not inherit executable/config/repository overrides from the caller.
    env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
    env.update(GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull,
               GIT_TERMINAL_PROMPT='0', GIT_PAGER='cat', GIT_EDITOR='false',
               GIT_SEQUENCE_EDITOR='false', GIT_NO_REPLACE_OBJECTS='1')
    return env


def checked_repo(path: Path) -> Path:
    path = path.resolve()
    root = next((p for p in [path, *path.parents] if (p / '.git').exists()), None)
    if root is None:
        raise ValueError('Not a Git repository')
    git_dir = root / '.git'
    if git_dir.is_symlink() or not git_dir.is_dir():
        raise ValueError('Linked worktrees and submodules are not supported')
    for directory, dirs, files in os.walk(git_dir, followlinks=False):
        for name in dirs + files:
            p = Path(directory) / name
            if p.is_symlink() or not (p.is_dir() or stat.S_ISREG(p.stat().st_mode)):
                raise ValueError('Git metadata must contain only regular files and directories')
    for name in ['objects/info/alternates', 'objects/info/http-alternates', 'commondir', 'config.worktree']:
        if (git_dir / name).exists():
            raise ValueError('External Git storage/worktree configuration is not supported')
    config = configparser.RawConfigParser(strict=True)
    try:
        with (git_dir / 'config').open() as stream:
            config.read_file(stream)
    except (OSError, configparser.Error) as error:
        raise ValueError('Cannot safely parse repository configuration') from error
    allowed = {
        'core': {'repositoryformatversion', 'filemode', 'bare', 'logallrefupdates', 'ignorecase', 'precomposeunicode'},
        'user': {'name', 'email'},
        'remote': {'url', 'pushurl', 'fetch', 'tagopt'},
        'branch': {'remote', 'merge', 'description'},
    }
    if config.defaults():
        raise ValueError('Git configuration defaults are not supported')
    for section in config.sections():
        if any('\n' in value or '\r' in value for value in config[section].values()):
            raise ValueError('Multiline Git configuration is not supported')
        group = section.split(' ', 1)[0].lower()
        if group not in allowed or not set(config[section]) <= allowed[group]:
            raise ValueError(f'Unsupported local Git configuration: {section}')
    if config.get('core', 'bare', fallback='false').lower() != 'false':
        raise ValueError('Bare repositories are not supported')
    return root


def git_args(args):
    if args[0] == 'diff':
        args = ['diff', '--no-ext-diff', '--no-textconv', *args[1:]]
    return ['git', *SAFE_OPTIONS, *args]
