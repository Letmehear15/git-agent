"""Input validation must preserve valid payloads and execution policy."""
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from git_agent.eval.models import load_cases
from git_agent.llm.execution import ToolExecutor
from git_agent.llm.tool_arguments import ARGUMENT_MODELS, argument_error


@pytest.mark.parametrize('name,arguments', [
    ('search_book', {'query': ' fetch / pull? '}),
    ('read_section', {'section_id': 'chapter/file.asc#anchor'}),
    ('repo_state', {}),
    ('run_git', {'command': 'git status'}),
    ('simulate_git', {'commands': ['git status', 'git reset --hard HEAD']}),
])
def test_valid_arguments_are_forwarded_unchanged(name, arguments):
    invoke = Mock(return_value={'ok': True})
    tool = Mock()
    runner = ToolExecutor({name: tool}, invoke, Mock())
    call = SimpleNamespace(function=SimpleNamespace(name=name, arguments=arguments))
    assert runner.execute(call) == (name, {'ok': True})
    invoke.assert_called_once_with(name, tool, arguments)
    assert ARGUMENT_MODELS[name].model_validate(arguments).model_dump() == arguments


@pytest.mark.parametrize('name,arguments', [
    ('search_book', {'query': 123}),
    ('read_section', {'section_id': False}),
    ('repo_state', {'command': 'git reset --hard HEAD'}),
    ('run_git', {'command': ['git', 'status']}),
    ('simulate_git', {'commands': 'git status'}),
    ('simulate_git', {'commands': []}),
    ('simulate_git', {'commands': ['git status'] * 6}),
    ('simulate_git', {'commands': [123]}),
    ('search_book', {}),
    ('search_book', {'query': 'stash', 'extra': True}),
])
def test_invalid_arguments_never_invoke_tool(name, arguments):
    invoke = Mock()
    runner = ToolExecutor({name: Mock()}, invoke, Mock())
    result = runner.execute(SimpleNamespace(function=SimpleNamespace(name=name, arguments=arguments)))[1]
    assert 'error' in result
    invoke.assert_not_called()


def test_existing_command_error_messages():
    assert argument_error('run_git', {}) == {'error': 'Command must be a string', 'executed': False}
    assert argument_error('simulate_git', {'commands': []}) == {'error': 'Provide between 1 and 5 Git commands'}


def test_command_permissions_are_still_the_tools_responsibility():
    # Pydantic validates shape, never grants permission to execute this command.
    assert argument_error('run_git', {'command': 'git arbitrary-command'}) is None


def test_eval_cases_round_trip_without_new_keys():
    path = Path(__file__).parents[1] / 'src/git_agent/eval/cases.json'
    assert load_cases(path) == json.loads(path.read_text())


@pytest.mark.parametrize('change', [
    {'question': 123}, {'expected_sections': 'one'},
    {'repository_fixture': 'unknown'}, {'unexpected': True},
])
def test_invalid_eval_cases_fail_on_load(tmp_path, change):
    case = {'id': 'test', 'question': 'stash?', 'expected_sections': [], 'answer_rubric': 'Explain stash'}
    case.update(change)
    path = tmp_path / 'cases.json'
    path.write_text(json.dumps([case]))
    with pytest.raises(ValidationError):
        load_cases(path)
