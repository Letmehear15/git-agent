import importlib
import subprocess
from pathlib import Path
from unittest.mock import patch
import pytest
from git_agent.tools.run_git.git_safety import checked_repo, git_environment
from git_agent.tools.simulate_git.simulate_git import safe_copy
from git_agent.tools.simulate_git.utils import run_in_docker, validate_command
run_module = importlib.import_module('git_agent.tools.run_git.run_git')

@pytest.fixture
def repo(tmp_path):
    subprocess.run(['git', 'init', str(tmp_path)], check=True, capture_output=True)
    subprocess.run(['git', '-C', str(tmp_path), 'config', 'user.name', 'Test'], check=True)
    subprocess.run(['git', '-C', str(tmp_path), 'config', 'user.email', 'test@example.invalid'], check=True)
    return tmp_path

@pytest.mark.parametrize('key', ['core.fsmonitor', 'core.pager', 'core.editor', 'core.sshCommand', 'core.worktree', 'filter.evil.clean', 'filter.evil.process', 'diff.external', 'diff.evil.textconv', 'alias.status', 'include.path', 'gpg.program', 'credential.helper'])
def test_config_rejected_before_execution(repo, key):
    marker = repo / 'executed'
    subprocess.run(['git', '-C', str(repo), 'config', key, f'touch {marker}'], check=True)
    with patch.object(Path, 'cwd', return_value=repo), patch.object(run_module.typer, 'confirm') as confirm, patch.object(run_module.subprocess, 'run') as execute:
        assert run_module.run_git('git status')['executed'] is False
        confirm.assert_not_called()
        execute.assert_not_called()
    assert not marker.exists()

@pytest.mark.parametrize('command', ['git "', 'git -c x=y status', 'git diff --output=/tmp/x', 'git status; touch bad', '', None])
def test_bad_command(command):
    with patch.object(run_module.typer, 'confirm') as confirm:
        assert not run_module.run_git(command)['executed']
        confirm.assert_not_called()

def test_decline(repo):
    with patch.object(Path, 'cwd', return_value=repo), patch.object(run_module.typer, 'confirm', return_value=False), patch.object(run_module.subprocess, 'run') as execute:
        assert not run_module.run_git('git reset --hard HEAD')['executed']
        execute.assert_not_called()

def test_real_safe_status_and_hook(repo):
    marker = repo / 'executed'
    hook = repo / '.git/hooks/post-index-change'
    hook.write_text(f'#!/bin/sh\ntouch {marker}\n')
    hook.chmod(0o755)
    with patch.object(Path, 'cwd', return_value=repo), patch.object(run_module.typer, 'confirm', return_value=True):
        result = run_module.run_git('git status')
    assert result['exit_code'] == 0
    assert not marker.exists()

def test_environment(monkeypatch):
    for key in ['GIT_DIR', 'GIT_WORK_TREE', 'GIT_CONFIG_COUNT', 'GIT_EXTERNAL_DIFF']:
        monkeypatch.setenv(key, 'evil')
        assert key not in git_environment()

def test_symlinks(repo, tmp_path_factory):
    outside = tmp_path_factory.mktemp('outside') / 'secret'
    outside.write_text('secret')
    (repo / 'link').symlink_to(outside)
    with pytest.raises(ValueError): safe_copy(repo, repo.parent / 'unsafe-copy')
    (repo / 'link').unlink()
    (repo / 'file').write_text('safe')
    (repo / 'link').symlink_to('file')
    destination = repo.parent / 'safe-copy'
    safe_copy(repo, destination)
    assert (destination / 'link').is_symlink()
    assert (destination / 'link').read_text() == 'safe'
    assert outside.read_text() == 'secret'

def test_external_git_storage(repo):
    (repo / '.git/objects/info/alternates').write_text('/outside')
    with pytest.raises(ValueError): checked_repo(repo)

def test_metadata_symlink(repo):
    config = repo / '.git/config'
    data = config.read_text()
    config.unlink()
    (repo / 'config').write_text(data)
    config.symlink_to('../config')
    with pytest.raises(ValueError): checked_repo(repo)

def test_timeout_cleanup():
    completed = subprocess.CompletedProcess([], 0, stdout='', stderr='')
    with patch('git_agent.tools.sandbox.docker.subprocess.run', side_effect=[subprocess.TimeoutExpired('docker', 15), completed, completed]) as run:
        result = run_in_docker(Path('/tmp/test'), ['status'])
    assert result['exit_code'] == -1
    launch = run.call_args_list[0].args[0]
    assert launch[launch.index('--network') + 1] == 'none'
    assert '--read-only' in launch
    assert run.call_args_list[1].args[0][:3] == ['docker', 'rm', '-f']
    assert run.call_args_list[1].args[0][3] == launch[launch.index('--name') + 1]

def test_cleanup_failure_is_not_success():
    completed = subprocess.CompletedProcess([], 0, stdout='', stderr='')
    failure = subprocess.CompletedProcess([], 1, stdout='', stderr='daemon offline')
    with patch('git_agent.tools.sandbox.docker.subprocess.run', side_effect=[completed, failure, failure]):
        with pytest.raises(RuntimeError, match='cleanup failed'):run_in_docker(Path('/tmp/test'), ['status'])

def test_real_timeout_reports_partial_changes(repo):
    with patch.object(Path, 'cwd', return_value=repo), patch.object(run_module.typer, 'confirm', return_value=True), patch.object(run_module.subprocess, 'run', side_effect=subprocess.TimeoutExpired('git', 15)):
        result = run_module.run_git('git reset --hard HEAD')
    assert result['executed'] and result['timed_out']

def test_fifo_rejected(repo):
    import os
    os.mkfifo(repo / 'pipe')
    with pytest.raises(ValueError):safe_copy(repo, repo.parent / 'fifo-copy')

@pytest.mark.parametrize('commands', [None, [], 'git status', [None], ['git status'] * 6])
def test_simulation_bad_input(commands):
    from git_agent.tools.simulate_git.simulate_git import simulate_git
    assert 'error' in simulate_git(commands)

@pytest.mark.skipif(__import__('os').getenv('RUN_DOCKER_TEST') != '1', reason='Opt-in Docker integration')
def test_real_docker_only_changes_temporary_copy(repo):
    from git_agent.tools.simulate_git.simulate_git import simulate_git
    def git(*args):
        return subprocess.run(['git', *args], cwd=repo, env=git_environment(), check=True, capture_output=True, text=True).stdout
    for i in range(2):
        (repo / 'tracked').write_text(str(i))
        git('add', 'tracked')
        git('commit', '-m', f'Commit {i}')
    (repo / 'tracked').write_text('uncommitted')
    (repo / 'untracked').write_text('preserve')
    before = git('rev-parse', 'HEAD'), git('status', '--porcelain')
    with patch.object(Path, 'cwd', return_value=repo):
        result = simulate_git(['git reset --hard HEAD~1', 'git clean -fd'])
    assert result.get('executed_in_temporary_copy'), result
    assert all(c['exit_code'] == 0 for c in result['commands']), result
    assert result['head_before'] != result['head_after']
    assert before == (git('rev-parse', 'HEAD'), git('status', '--porcelain'))
    assert (repo / 'tracked').read_text() == 'uncommitted'
    assert (repo / 'untracked').read_text() == 'preserve'

def test_indented_config_cannot_hide_worktree(repo):
    (repo / '.git/config').write_text('[core]\nfilemode = true\n    worktree = /outside\n')
    with pytest.raises(ValueError, match='Multiline'): checked_repo(repo)

def test_ignored_venv_symlink_preserves_index_and_worktree(repo, tmp_path_factory):
    def git(*args):
        return subprocess.run(['git', *args], cwd=repo, env=git_environment(),
                              check=True, capture_output=True).stdout
    outside = tmp_path_factory.mktemp('python') / 'python3'
    outside.write_text('external interpreter')
    (repo / '.gitignore').write_text('.venv/\n__pycache__/\n')
    (repo / 'tracked').write_text('committed')
    git('add', '.')
    git('commit', '-m', 'base')
    (repo / 'tracked').write_text('staged')
    git('add', 'tracked')
    (repo / 'tracked').write_text('unstaged')
    (repo / 'untracked').write_text('keep me')
    (repo / '.venv/bin').mkdir(parents=True)
    (repo / '.venv/bin/python3').symlink_to(outside)
    before = git('status', '--porcelain'), git('diff', '--cached'), git('diff')
    destination = repo.parent / 'venv-copy'
    assert '.venv' in safe_copy(repo, destination)
    assert not (destination / '.venv').exists()
    assert (destination / 'untracked').read_text() == 'keep me'
    assert (destination / 'tracked').read_text() == 'unstaged'
    def copied_git(*args):
        return subprocess.run(['git', *args], cwd=destination, env=git_environment(),
                              check=True, capture_output=True).stdout
    assert before == (copied_git('status', '--porcelain'), copied_git('diff', '--cached'), copied_git('diff'))
    # Destructive operation is confined to the disposable copy, not the source.
    copied_git('reset', '--hard', 'HEAD')
    assert (destination / 'tracked').read_text() == 'committed'
    assert (destination / 'untracked').read_text() == 'keep me'
    assert before == (git('status', '--porcelain'), git('diff', '--cached'), git('diff'))
    assert outside.read_text() == 'external interpreter'

@pytest.mark.parametrize('tracked_in_head', [False, True])
def test_tracked_cache_is_never_excluded(repo, tracked_in_head):
    def git(*args):
        return subprocess.run(['git', *args], cwd=repo, env=git_environment(), check=True, capture_output=True)
    (repo / '.gitignore').write_text('.venv/\n')
    (repo / '.venv').mkdir()
    (repo / '.venv/tracked').write_text('preserve')
    git('add', '.gitignore')
    git('add', '-f', '.venv/tracked')
    if tracked_in_head:
        git('commit', '-m', 'tracked environment file')
        git('rm', '--cached', '.venv/tracked')
    destination = repo.parent / ('tracked-cache-' + str(tracked_in_head))
    assert '.venv' not in safe_copy(repo, destination)
    assert (destination / '.venv/tracked').read_text() == 'preserve'


def test_nonignored_environment_external_symlink_still_rejected(repo, tmp_path_factory):
    outside = tmp_path_factory.mktemp('outside-python') / 'python3'
    outside.write_text('do not read')
    (repo / '.venv/bin').mkdir(parents=True)
    (repo / '.venv/bin/python3').symlink_to(outside)
    with pytest.raises(ValueError, match='External symlink'):
        safe_copy(repo, repo.parent / 'nonignored-copy')


def test_ignored_directory_obstructing_head_path_is_preserved(repo):
    def git(*args):
        return subprocess.run(['git', *args], cwd=repo, env=git_environment(), check=True, capture_output=True)
    (repo / '.venv').write_text('tracked file')
    git('add', '.venv')
    git('commit', '-m', 'tracked path')
    git('rm', '.venv')
    (repo / '.gitignore').write_text('.venv/\n')
    (repo / '.venv').mkdir()
    (repo / '.venv/untracked').write_text('obstructs reset target')
    destination = repo.parent / 'obstruction-copy'
    assert '.venv' not in safe_copy(repo, destination)
    assert (destination / '.venv/untracked').exists()

@pytest.mark.skipif(__import__('os').getenv('RUN_DOCKER_TEST') != '1', reason='Opt-in Docker integration')
def test_simulate_reset_head_with_ignored_venv(repo, tmp_path_factory):
    from git_agent.tools.simulate_git.simulate_git import simulate_git
    def git(*args):
        return subprocess.run(['git', *args], cwd=repo, env=git_environment(),
                              check=True, capture_output=True).stdout
    (repo / '.gitignore').write_text('.venv/\n')
    (repo / 'tracked').write_text('base')
    git('add', '.')
    git('commit', '-m', 'base')
    (repo / 'tracked').write_text('staged')
    git('add', 'tracked')
    (repo / 'tracked').write_text('unstaged')
    (repo / 'untracked').write_text('preserve')
    outside = tmp_path_factory.mktemp('interpreter') / 'python3'
    outside.write_text('external interpreter')
    (repo / '.venv/bin').mkdir(parents=True)
    (repo / '.venv/bin/python3').symlink_to(outside)
    before = git('status', '--porcelain'), git('diff', '--cached'), git('diff')
    with patch.object(Path, 'cwd', return_value=repo):
        result = simulate_git(['git reset --hard HEAD', 'git status --short'])
    assert result.get('simulation_succeeded'), result
    assert '.venv' in result['excluded_paths']
    assert result['head_before'] == result['head_after']
    assert '?? untracked' in result['after']
    assert 'tracked' not in result['after'].replace('untracked', '')
    assert before == (git('status', '--porcelain'), git('diff', '--cached'), git('diff'))
    assert outside.read_text() == 'external interpreter'
