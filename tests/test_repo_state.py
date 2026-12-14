"""State reads must never execute Git on the user's host."""
import importlib
import os
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

from git_agent.tools.repository.state import collect_state
from git_agent.tools.sandbox.docker import run_in_docker

state_tool = importlib.import_module('git_agent.tools.repo_state')


@pytest.fixture
def repository(tmp_path):
    # Minimal metadata suffices for policy tests; no host Git is needed.
    repo = tmp_path / 'repo'
    (repo / '.git').mkdir(parents=True)
    (repo / '.git/config').write_text('[core]\n repositoryformatversion = 0\n bare = false\n')
    return repo


def test_state_format_and_read_only_routing(repository, monkeypatch):
    monkeypatch.chdir(repository)
    outputs = ['main\n', 'abc123\n', ' M tracked.txt\n?? new.txt\n', 'abc123|subject|with pipe\n']
    with patch.object(state_tool, 'run_in_docker', side_effect=[
        {'stdout': text, 'stderr': '', 'exit_code': 0} for text in outputs
    ]) as runner:
        result = state_tool.repo_state()
    assert result == {
        'current_branch': 'main', 'head': 'abc123', 'has_changes': True,
        'status': ['M tracked.txt', '?? new.txt'],
        'last_commits': [{'hash': 'abc123', 'message': 'subject|with pipe'}],
    }
    assert len(runner.call_args_list) == 4
    assert all(call.args[0] == repository and call.kwargs == {'read_only': True}
               for call in runner.call_args_list)


def test_detached_head_and_clean_state():
    results = iter(['', 'abc', '', 'abc|message'])
    result = collect_state(lambda _: {'stdout': next(results), 'stderr': '', 'exit_code': 0})
    assert result['current_branch'] is None
    assert result['has_changes'] is False


@pytest.mark.parametrize('config', [
    '[core]\n fsmonitor = /tmp/evil\n',
    '[include]\n path = /tmp/evil\n',
    '[alias]\n status = !evil\n',
    '[filter "evil"]\n process = evil\n',
])
def test_unsafe_config_rejected_before_container(repository, config):
    (repository / '.git/config').write_text(config)
    with patch.object(state_tool, 'run_in_docker') as runner:
        result = state_tool.run_git_command(repository, ['status', '--porcelain'])
    assert result['exit_code'] == -1
    runner.assert_not_called()


def test_external_metadata_rejected(repository, tmp_path):
    outside = tmp_path / 'outside'
    outside.write_text('secret')
    (repository / '.git/HEAD').symlink_to(outside)
    with patch.object(state_tool, 'run_in_docker') as runner:
        assert state_tool.run_git_command(repository, ['rev-parse', 'HEAD'])['exit_code'] == -1
    runner.assert_not_called()


def test_worktree_venv_symlink_is_not_followed(repository, tmp_path):
    (repository / '.venv/bin').mkdir(parents=True)
    (repository / '.venv/bin/python3').symlink_to(tmp_path / 'external-python')
    with patch.object(state_tool, 'run_in_docker', return_value={'stdout': '', 'stderr': '', 'exit_code': 0}) as runner:
        assert state_tool.run_git_command(repository, ['status', '--porcelain'])['exit_code'] == 0
    runner.assert_called_once_with(repository, ['status', '--porcelain'], read_only=True)


def test_arbitrary_commands_rejected(repository):
    with patch.object(state_tool, 'run_in_docker') as runner:
        assert state_tool.run_git_command(repository, ['reset', '--hard', 'HEAD'])['exit_code'] == -1
    runner.assert_not_called()


@pytest.mark.parametrize('error', [RuntimeError('Sandbox cleanup failed'), OSError('Docker unavailable')])
def test_error_returns_without_host_fallback(repository, monkeypatch, error):
    monkeypatch.chdir(repository)
    with patch.object(state_tool, 'run_in_docker', side_effect=error) as runner:
        assert state_tool.repo_state() == {'error': str(error)}
    runner.assert_called_once()


def test_docker_read_only_policy_and_environment(tmp_path, monkeypatch):
    monkeypatch.setenv('GIT_CONFIG_COUNT', '1')
    monkeypatch.setenv('GIT_CONFIG_KEY_0', 'core.fsmonitor')
    monkeypatch.setenv('GIT_CONFIG_VALUE_0', 'evil')
    completed = subprocess.CompletedProcess([], 0, stdout='', stderr='')
    with patch('git_agent.tools.sandbox.docker.subprocess.run', return_value=completed) as run:
        run_in_docker(tmp_path, ['status', '--porcelain'], read_only=True)
    command = run.call_args_list[0].args[0]
    assert command[command.index('--mount') + 1].endswith(',target=/repo,readonly')
    assert command[command.index('--network') + 1] == 'none'
    assert '--read-only' in command
    assert 'GIT_OPTIONAL_LOCKS=0' in command
    assert 'core.fsmonitor=false' in command
    assert 'evil' not in command
    assert all(call.args[0][0] == 'docker' for call in run.call_args_list)


@pytest.mark.skipif(os.getenv('RUN_DOCKER_TEST') != '1', reason='Opt-in Docker integration')
def test_real_read_only_state_preserves_repository(tmp_path, monkeypatch):
    from git_agent.eval.repository import fixture, fingerprint

    repo = tmp_path / 'repo'
    fixture(repo, 'reset')
    (repo / '.venv/bin').mkdir(parents=True)
    (repo / '.venv/bin/python3').symlink_to('/outside/python3')
    # fingerprint only regular fixture files; the link itself must stay unchanged.
    link = repo / '.venv/bin/python3'
    link.unlink()
    before = fingerprint(repo)
    link.symlink_to('/outside/python3')
    monkeypatch.chdir(repo)
    result = state_tool.repo_state()
    assert 'error' not in result, result
    assert result['current_branch'] == 'main'
    assert result['has_changes']
    assert any('tracked.txt' in line for line in result['status'])
    assert any('untracked.txt' in line for line in result['status'])
    assert os.readlink(link) == '/outside/python3'
    denied = run_in_docker(repo, ['reset', '--hard', 'HEAD'], read_only=True)
    assert denied['exit_code'] != 0
    link.unlink()
    assert fingerprint(repo) == before
