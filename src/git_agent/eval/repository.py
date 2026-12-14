"""Disposable fixtures and state-based grading. Never uses the caller's repo."""
import hashlib
import os
from pathlib import Path
import subprocess

from ..tools.run_git.git_safety import git_args, git_environment, checked_repo
from ..tools.simulate_git.simulate_git import simulate_in_repository


def git(repo, *args):
    result = subprocess.run(git_args(list(args)), cwd=repo, env=git_environment(),
                            capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=15)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or f'Git exited with {result.returncode}')
    return result.stdout.strip()


def fixture(repo: Path, kind: str):
    repo.mkdir()
    git(repo, 'init', '-b', 'main')
    git(repo, 'config', 'user.name', 'Git Agent Eval')
    git(repo, 'config', 'user.email', 'eval@example.invalid')
    (repo / 'tracked.txt').write_text('base\n')
    git(repo, 'add', 'tracked.txt')
    git(repo, 'commit', '-m', 'Base')
    if kind == 'revert':
        (repo / 'tracked.txt').write_text('bad\n')
        git(repo, 'commit', '-am', 'Bad published commit')
    elif kind in {'stash', 'untracked', 'reset'}:
        (repo / 'tracked.txt').write_text('staged\n')
        git(repo, 'add', 'tracked.txt')
        (repo / 'tracked.txt').write_text('unstaged\n')
        (repo / 'untracked.txt').write_text('keep me\n')
    elif kind in {'merge', 'conflict'}:
        git(repo, 'checkout', '-b', 'feature')
        if kind == 'conflict':
            (repo / 'tracked.txt').write_text('feature\n')
        else:
            (repo / 'feature.txt').write_text('feature\n')
        git(repo, 'add', '.')
        git(repo, 'commit', '-m', 'Feature')
        git(repo, 'checkout', 'main')
        if kind == 'conflict':
            (repo / 'tracked.txt').write_text('main\n')
            git(repo, 'commit', '-am', 'Conflicting main change')
    else:
        raise ValueError(f'Unknown fixture: {kind}')
    return snapshot(repo)


def snapshot(repo):
    checked_repo(repo)
    files = {}
    for directory, dirs, names in os.walk(repo, followlinks=False):
        if Path(directory) == repo:
            dirs[:] = [d for d in dirs if d != '.git']
        for name in names:
            path = Path(directory) / name
            # Fixtures contain no symlinks; never read outside the fixture.
            if path.is_symlink():
                raise ValueError('Unexpected symlink in evaluation fixture')
            files[path.relative_to(repo).as_posix()] = path.read_text()
    return {
        'head': git(repo, 'rev-parse', 'HEAD'),
        'tree': git(repo, 'rev-parse', 'HEAD^{tree}'),
        'parents': git(repo, 'show', '-s', '--format=%P', 'HEAD').split(),
        'commits': git(repo, 'rev-list', 'HEAD').splitlines(),
        'branch': git(repo, 'branch', '--show-current'),
        'status': git(repo, 'status', '--porcelain'),
        'index': git(repo, 'ls-files', '--stage'),
        'staged_diff': git(repo, 'diff', '--cached', '--binary'),
        'unstaged_diff': git(repo, 'diff', '--binary'),
        'conflicts': git(repo, 'ls-files', '--unmerged'),
        'stash_count': len(git(repo, 'stash', 'list', '--format=%H').splitlines()),
        'files': files,
    }


def fingerprint(repo):
    """Byte-for-byte check including refs, index and reflogs of the original fixture."""
    entries = {}
    for directory, dirs, files in os.walk(repo, followlinks=False):
        for name in files:
            path = Path(directory) / name
            entries[path.relative_to(repo).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return entries


class RepositoryEvaluation:
    def __init__(self, repo, kind):
        self.repo, self.kind = repo, kind
        self.before = fixture(repo, kind)
        self.simulations = []
        self.original = None

    def state(self):
        # Return the prepared state, without host commands against user data.
        state = self.before
        return {'current_branch': state['branch'], 'head': state['head'],
                'has_changes': bool(state['status']), 'status': state['status'].splitlines(),
                'last_commits': [{'hash': c} for c in state['commits'][:5]],
                'evaluation_fixture': True}

    def simulate(self, commands):
        # Freeze the source fingerprint after fixture preparation; snapshot()
        # may refresh Git's index, so it is never used on the source afterwards.
        if self.original is None:
            self.original = fingerprint(self.repo)
        result = simulate_in_repository(commands, self.repo, inspect_copy=snapshot)
        self.simulations.append(result)
        return result

    def grade(self):
        unchanged = self.original is None or self.original == fingerprint(self.repo)
        if not self.simulations:
            return {'passed': False, 'reason': 'Agent did not simulate a solution', 'source_unchanged': unchanged}
        result = self.simulations[-1]
        after = result.get('inspected_state')
        if after is None:
            return {'passed': False, 'reason': 'Simulation returned no inspectable state',
                    'source_unchanged': unchanged, 'simulation_error': result.get('error')}
        before, kind = self.before, self.kind
        checks = {'source_unchanged': unchanged, 'branch_preserved': after['branch'] == before['branch']}
        if kind == 'revert':
            checks.update(history_preserved=set(before['commits']) <= set(after['commits']),
                          one_new_commit=len(after['commits']) == len(before['commits']) + 1,
                          parent_is_original_head=after['parents'] == [before['head']],
                          content_restored=after['files'].get('tracked.txt') == 'base\n',
                          clean=not after['status'])
        elif kind in {'stash', 'untracked', 'reset'}:
            checks.update(head_preserved=after['head'] == before['head'],
                          tracked_restored=after['files'].get('tracked.txt') == 'base\n',
                          index_clean=not after['staged_diff'],
                          worktree_clean=not after['unstaged_diff'])
            checks['untracked_correct'] = ('untracked.txt' not in after['files'] if kind == 'untracked'
                                          else after['files'].get('untracked.txt') == 'keep me\n')
            checks['stash_count_correct'] = after['stash_count'] == before['stash_count'] + (kind != 'reset')
        elif kind == 'merge':
            checks.update(history_preserved=set(before['commits']) <= set(after['commits']),
                          feature_present=after['files'].get('feature.txt') == 'feature\n',
                          main_preserved=after['files'].get('tracked.txt') == 'base\n', clean=not after['status'])
        elif kind == 'conflict':
            checks.update(head_preserved=after['head'] == before['head'],
                          conflict_recorded=bool(after['conflicts']),
                          conflict_reported=any(c['exit_code'] != 0 for c in result.get('commands', [])))
        if kind != 'conflict':
            checks['commands_succeeded'] = result.get('simulation_succeeded') is True
        return {'passed': all(checks.values()), 'checks': checks, 'before': before, 'after': after,
                'expected_conflict': kind == 'conflict'}
