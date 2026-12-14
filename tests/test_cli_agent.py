import json
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch
from typer.testing import CliRunner
from git_agent.main import app
from git_agent.llm.client import ask_llm
from git_agent.eval.eval import retrieval_metrics, answer_metrics


def response(content='', calls=None):
    return NS(message=NS(content=content, tool_calls=calls), prompt_eval_count=10, eval_count=5)


def tool(name='search_book', **args):
    return NS(function=NS(name=name, arguments=args))


def run(responses, **kwargs):
    with patch('git_agent.llm.client.traced_chat', side_effect=responses), patch('git_agent.llm.client.traced_tool_call', return_value=[{'section_id':'book#one','content':'Evidence'}]):
        return ask_llm('Explain rebase', **kwargs)


def test_missing_citation_repaired_and_history_preserved():
    answer, history = run([response(calls=[tool(query='rebase')]), response('Uncited'), response('Rebase [Pro Git: book#one]')], return_history=True)
    assert '[Pro Git: book#one]' in answer
    assert not any(isinstance(m, dict) and m.get('_citation_repair') for m in history)
    assert any(isinstance(m, dict) and m.get('role') == 'tool' for m in history)


def test_invalid_citation_blocked():
    result=run([response('Wrong [Pro Git: fake]'),response('Wrong [Pro Git: fake]')])
    assert 'Unable to provide' in result
    assert '[Pro Git: fake]' not in result


def test_no_sources_no_citation_required():
    assert 'Hello' in run([response('Hello')])


def test_errors_and_greetings_with_history():
    history=[{'role':'tool','tool_name':'search_book','content':json.dumps([{'section_id':'book#one'}])}]
    with patch('git_agent.llm.client.traced_chat', return_value=response('Hello!')):
        assert 'Hello!' in ask_llm('Hello!', history=history)
    assert 'Error:' in run([response('Error: unavailable')], history=history)


def test_verbose_and_quiet(capsys):
    run([response(calls=[tool(query='rebase')]),response('Text [Pro Git: book#one]')])
    assert 'Tool:' not in capsys.readouterr().out
    run([response(calls=[tool(query='rebase')]),response('Text [Pro Git: book#one]')],verbose=True)
    output=capsys.readouterr().out
    assert all(s in output for s in ['Tool:', 'arguments:', 'Result:', 'Tokens:', 'cost:'])


def test_eval_execution_disabled():
    with patch('git_agent.llm.client.traced_chat',side_effect=[response(calls=[tool('run_git',command='git reset --hard HEAD')]),response('Error: disabled')]),patch('git_agent.llm.client.traced_tool_call') as execute:
        ask_llm('Execute reset',allow_execution=False)
        execute.assert_not_called()


def test_cli_help():
    runner=CliRunner()
    for args in [[],['ask'],['chat'],['ingest'],['eval']]:
        result=runner.invoke(app,[*args,'--help'])
        assert result.exit_code==0,result.output
    assert '--verbose' in runner.invoke(app,['ask','--help']).output
    assert '--verbose' in runner.invoke(app,['chat','--help']).output


def test_chat_history_clear_and_verbose():
    import importlib
    module=importlib.import_module('git_agent.commands.chat')
    with patch.object(module.console,'input',side_effect=['one','two','/clear','three','/exit']),patch.object(module,'ask_llm',side_effect=[('a',['h1']),('b',['h2']),('c',['h3'])]) as ask,patch.object(module,'get_client'):
        module.chat(verbose=True)
    assert ask.call_args_list[1].kwargs['history']==['h1']
    assert ask.call_args_list[2].kwargs['history']==[]
    assert ask.call_args_list[0].kwargs['verbose']


def test_metrics_and_cases():
    case={'expected_sections':['book#a'],'answer_rubric':'Explain safely'}
    assert retrieval_metrics(case,[{'section_id':'book#b'},{'section_id':'book#a'}])['mrr_at_5']==.5
    metric=answer_metrics(case,'[Pro Git: invented]',[])
    assert metric['invalid_citations']==['invented']
    assert metric['manual_review_required']
    cases=json.loads(Path('src/git_agent/eval/cases.json').read_text())
    assert len(cases)==20
    assert len({c['id'] for c in cases})==20

def test_unrelated_question_does_not_require_historical_citation():
    history=[{'role':'tool','tool_name':'search_book','content':json.dumps([{'section_id':'book#one'}])}]
    with patch('git_agent.llm.client.traced_chat',return_value=response('I cannot provide a weather forecast.')) as chat:
        result=ask_llm('What is the weather?', history=history)
    assert 'weather forecast' in result
    assert chat.call_count==1


def test_empty_search_does_not_invent_sources():
    with patch('git_agent.llm.client.traced_chat',side_effect=[response(calls=[tool(query='quantum')]),response('No relevant Pro Git source found.')]),patch('git_agent.llm.client.traced_tool_call',return_value=[]):
        result=ask_llm('Explain quantum teleport')
    assert '[Pro Git:' not in result


def test_verbose_available_cost(capsys):
    r=response('Hello!')
    r.total_cost=0.002
    with patch('git_agent.llm.client.traced_chat',return_value=r):
        ask_llm('Hello!',verbose=True)
    assert '0.002' in capsys.readouterr().out


def test_summary_bounded():
    from git_agent.llm.client import short_result
    assert len(short_result({'content':'x'*10000}))<=501


def test_ask_verbose_forwarded():
    with patch('git_agent.commands.ask.ask_llm',return_value='Answer') as ask,patch('git_agent.commands.ask.get_client'):
        result=CliRunner().invoke(app,['ask','What is Git?','--verbose'])
    assert result.exit_code==0,result.output
    ask.assert_called_once_with('What is Git?',verbose=True)


def test_eval_json_and_metrics_are_separate(tmp_path):
    from git_agent.eval.eval import run_eval
    def answer(question, **kwargs):
        assert kwargs['allow_execution'] is False
        return 'No relevant Pro Git source found.'
    with patch('git_agent.eval.eval.search_book',return_value=[]),patch('git_agent.eval.eval.ask_llm',side_effect=answer):
        report=run_eval(output=str(tmp_path/'eval.json'))
    assert report['retrieval_summary']['hit_at_5']==0
    assert report['answer_summary']['evaluated']==20
    assert 'semantic_quality' in report['answer_summary']
    assert len(json.loads((tmp_path/'eval.json').read_text())['results'])==20
