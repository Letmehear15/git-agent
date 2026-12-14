"""State-based eval regressions; all repositories are temporary."""
import os
import shlex
from unittest.mock import patch

import pytest
from git_agent.eval.repository import RepositoryEvaluation, fixture, snapshot
from git_agent.tools.simulate_git.utils import validate_command
from git_agent.tools.simulate_git.simulate_git import safe_copy


@pytest.mark.parametrize('command', [
    'git revert --no-edit HEAD', 'git revert --abort', 'git stash push',
    'git stash push -u', 'git stash push --include-untracked',
    'git stash apply', 'git stash pop', 'git stash list',
    'git merge --no-edit feature', 'git merge --no-edit feature/topic', 'git merge --abort',
])
def test_supported_commands(command):
    assert validate_command(shlex.split(command))


@pytest.mark.parametrize('command', [
    'git revert HEAD', 'git revert --no-edit HEAD~20', 'git stash clear',
    'git stash push --all', 'git stash pop --index', 'git merge feature',
    'git merge --no-edit --upload-pack=evil', 'git merge --no-edit ../outside',
    'git merge --no-edit feature;touch', 'git merge --no-edit feature --strategy=evil',
    'git -c core.editor=evil revert --no-edit HEAD',
])
def test_other_forms_still_blocked(command):
    assert not validate_command(shlex.split(command))


def test_no_simulation_is_a_failed_eval(tmp_path):
    evaluation = RepositoryEvaluation(tmp_path / 'repo', 'revert')
    result = evaluation.grade()
    assert not result['passed']
    assert result['source_unchanged']


def test_unchanged_state_cannot_pass_revert_eval(tmp_path):
    evaluation = RepositoryEvaluation(tmp_path / 'repo', 'revert')
    evaluation.simulations.append({'inspected_state': evaluation.before, 'simulation_succeeded': True})
    result = evaluation.grade()
    assert not result['passed']
    assert not result['checks']['one_new_commit']


def test_fixture_contains_staged_unstaged_and_untracked_changes(tmp_path):
    state = fixture(tmp_path / 'repo', 'stash')
    assert state['staged_diff']
    assert state['unstaged_diff']
    assert state['files']['untracked.txt'] == 'keep me\n'


def test_tracked_path_on_merge_branch_not_excluded(tmp_path):
    from git_agent.eval.repository import git
    root = tmp_path / 'repo'
    fixture(root, 'merge')
    git(root, 'checkout', 'feature')
    (root / '.venv').write_text('tracked on feature')
    git(root, 'add', '.venv')
    git(root, 'commit', '-m', 'Feature tracked environment path')
    git(root, 'checkout', 'main')
    (root / '.gitignore').write_text('.venv/\n')
    (root / '.venv').mkdir()
    (root / '.venv/untracked').write_text('obstructing directory')
    destination = tmp_path / 'copy'
    assert '.venv' not in safe_copy(root, destination)
    assert (destination / '.venv/untracked').exists()


def test_real_execution_stays_disabled_with_fixture_overrides():
    from types import SimpleNamespace as NS
    from git_agent.llm.client import ask_llm
    responses = [NS(message=NS(content='', tool_calls=[NS(function=NS(name='run_git', arguments={'command':'git revert --no-edit HEAD'}))]), prompt_eval_count=1, eval_count=1),
                 NS(message=NS(content='Execution is disabled.', tool_calls=None), prompt_eval_count=1, eval_count=1)]
    with patch('git_agent.llm.client.traced_chat', side_effect=responses), patch('git_agent.llm.client.traced_tool_call') as execute:
        ask_llm('Execute revert', allow_execution=False, tool_overrides={'repo_state': lambda: {}})
    execute.assert_not_called()


@pytest.mark.skipif(os.getenv('RUN_DOCKER_TEST') != '1', reason='Requires the sandbox Docker image')
@pytest.mark.parametrize('kind,commands', [
    ('revert', ['git revert --no-edit HEAD']),
    ('stash', ['git stash push']),
    ('untracked', ['git stash push --include-untracked']),
    ('reset', ['git reset --hard HEAD']),
    ('merge', ['git merge --no-edit feature']),
    ('conflict', ['git merge --no-edit feature']),
])
def test_docker_state_outcomes(tmp_path, kind, commands):
    evaluation = RepositoryEvaluation(tmp_path / 'repo', kind)
    result = evaluation.simulate(commands)
    grade = evaluation.grade()
    assert grade['passed'], (result, grade)


@pytest.mark.skipif(os.getenv('RUN_DOCKER_TEST') != '1', reason='Requires the sandbox Docker image')
def test_stash_roundtrip_preserves_work(tmp_path):
    evaluation = RepositoryEvaluation(tmp_path / 'repo', 'stash')
    result = evaluation.simulate(['git stash push', 'git stash pop'])
    after = result['inspected_state']
    assert result['simulation_succeeded']
    assert after['files'] == evaluation.before['files']
    assert after['head'] == evaluation.before['head']
    assert after['stash_count'] == evaluation.before['stash_count']
