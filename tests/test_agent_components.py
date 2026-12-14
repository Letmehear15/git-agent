"""Regression coverage for policy boundaries extracted from ask_llm."""
from types import SimpleNamespace
from unittest.mock import Mock

from git_agent.llm.execution import ToolExecutor
from git_agent.llm.reporting import TurnReporter


def call(name, **arguments):
    return SimpleNamespace(function=SimpleNamespace(name=name, arguments=arguments))


def executor(invoke, **kwargs):
    return ToolExecutor(tools={'run_git': Mock(), 'repo_state': Mock()},
                        invoke=invoke, reporter=Mock(), **kwargs)


def test_declined_command_is_not_repeated_and_does_not_leak_between_turns():
    invoke = Mock(return_value={'error': 'User declined execution', 'executed': False})
    first = executor(invoke)
    command = call('run_git', command='git reset --hard HEAD')
    first.execute(command)
    _, result = first.execute(command)
    assert result['error'] == 'User already declined this command'
    assert invoke.call_count == 1
    executor(invoke).execute(command)
    assert invoke.call_count == 2


def test_isolated_state_override_does_not_enable_real_execution():
    invoke = Mock(return_value={'head': 'abc'})
    runner = executor(invoke, allow_execution=False, isolated_tools={'repo_state'})
    assert runner.execute(call('repo_state'))[1] == {'head': 'abc'}
    assert runner.execute(call('run_git', command='git status'))[1]['executed'] is False
    assert invoke.call_count == 1


def test_tool_exception_is_logged_as_evidence():
    evidence = []
    runner = executor(Mock(side_effect=RuntimeError('unavailable')), evidence_log=evidence)
    name, result = runner.execute(call('repo_state'))
    assert result == {'error': 'unavailable', 'executed': False}
    assert evidence == [{'name': name, 'arguments': {}, 'result': result}]


def test_usage_accumulates_generations_and_is_quiet_by_default():
    console = Mock()
    reporter = TurnReporter(console)
    reporter.record(SimpleNamespace(prompt_eval_count=10, eval_count=5, total_cost=0.1))
    reporter.record(SimpleNamespace(prompt_eval_count=20, eval_count=7, total_cost=0.2))
    reporter.finish()
    assert (reporter.input_tokens, reporter.output_tokens) == (30, 12)
    assert abs(reporter.total_cost - 0.3) < 1e-10
    console.print.assert_not_called()
