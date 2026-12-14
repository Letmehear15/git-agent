import importlib
from types import SimpleNamespace as NS
from unittest.mock import patch

import pytest
from ollama import Message

from git_agent.llm.client import ask_llm
from git_agent.llm.conversation import NO_HISTORY_ANSWER, asks_about_conversation


def reply(content):
    return NS(message=Message(role='assistant', content=content),
              prompt_eval_count=1, eval_count=1)


@pytest.mark.parametrize('history', [None, [], [{'role':'system','content':'Example: git reset --hard HEAD'}],
                                    [Message(role='assistant', content='An orphan answer')]])
@pytest.mark.parametrize('question', [
    'What command were we discussing before?',
    'What did I ask earlier?', 'What was my last question?',
    'Do you remember what we talked about?', 'Summarize our conversation.',
    'О чём мы говорили раньше?',
])
def test_no_history_bypasses_model_and_tools(history, question):
    with patch('git_agent.llm.client.traced_chat') as model, patch('git_agent.llm.client.traced_tool_call') as tool:
        answer, updated = ask_llm(question, history=history, return_history=True)
    assert answer == NO_HISTORY_ANSWER
    assert updated == (history or [])
    model.assert_not_called()
    tool.assert_not_called()


def test_repeated_recall_does_not_create_fake_memory():
    history=[]
    with patch('git_agent.llm.client.traced_chat') as model:
        for _ in range(3):
            answer, history=ask_llm('What command were we discussing before?',history=history,return_history=True)
            assert answer==NO_HISTORY_ANSWER
            assert history==[]
    model.assert_not_called()


def test_normal_multi_turn_memory_with_ollama_messages():
    with patch('git_agent.llm.client.traced_chat',side_effect=[reply('Use git stash.'),reply('We discussed git stash.')]) as model:
        _, history=ask_llm('Explain git stash.',return_history=True)
        answer, updated=ask_llm('What command were we discussing before?',history=history,return_history=True)
    assert answer.startswith('We discussed git stash.')
    assert any(isinstance(m, Message) and m.content=='Use git stash.' for m in updated)
    assert any(isinstance(m, dict) and m.get('content')=='Explain git stash.' for m in model.call_args.kwargs['messages'])


def test_chat_clear_discards_all_previous_messages_and_tools():
    chat_module=importlib.import_module('git_agent.commands.chat')
    with patch.object(chat_module.console,'input',side_effect=[
        'Explain git stash.', 'Can you explain that further?', '/clear',
        'What command were we discussing before?', '/exit']), \
         patch.object(chat_module.console,'print') as output, \
         patch.object(chat_module,'get_client'), \
         patch('git_agent.llm.client.traced_chat',side_effect=[reply('Use git stash.'),reply('Stash temporarily saves changes.')]) as model:
        chat_module.chat()
    assert model.call_count==2  # No model call for recall after /clear.
    assert any(NO_HISTORY_ANSWER in str(getattr(c.args[0], 'markup', c.args[0]))
               for c in output.call_args_list if c.args)
    messages=model.call_args.kwargs['messages']
    assert any(isinstance(m, dict) and m.get('content')=='Explain git stash.' for m in messages)


def test_new_chat_session_has_no_old_memory():
    chat_module=importlib.import_module('git_agent.commands.chat')
    with patch.object(chat_module.console,'input',side_effect=[
        'Explain git stash.', '/exit', 'What command were we discussing before?', '/exit']), \
         patch.object(chat_module.console,'print') as output, \
         patch.object(chat_module,'get_client'), \
         patch('git_agent.llm.client.traced_chat',return_value=reply('Use git stash.')) as model:
        chat_module.chat()
        chat_module.chat()
    assert model.call_count==1
    assert any(NO_HISTORY_ANSWER in str(getattr(c.args[0], 'markup', c.args[0]))
               for c in output.call_args_list if c.args)


def test_prior_session_not_available_even_with_current_history():
    history=[{'role':'user','content':'Hello in this new session.'}]
    with patch('git_agent.llm.client.traced_chat') as model:
        answer=ask_llm('What did we discuss before /clear?',history=history)
    assert answer==NO_HISTORY_ANSWER
    model.assert_not_called()


@pytest.mark.parametrize('question', ['How do I inspect previous commits?', 'What does git reset --hard HEAD do?',
                                     'How do I recover a deleted branch?', 'Explain git stash.'])
def test_git_history_questions_are_not_conversation_recall(question):
    assert not asks_about_conversation(question)
    with patch('git_agent.llm.client.traced_chat',return_value=reply('Technical answer.')) as model:
        ask_llm(question)
    model.assert_called_once()


def test_invented_recollection_without_history_is_blocked():
    with patch('git_agent.llm.client.traced_chat',return_value=reply('We discussed git reset --hard HEAD.')):
        answer, history=ask_llm('Continue, please.',return_history=True)
    assert answer==NO_HISTORY_ANSWER
    assert history==[]


def test_before_git_operation_is_not_a_memory_question():
    question='What should I do before git reset?'
    assert not asks_about_conversation(question)
    with patch('git_agent.llm.client.traced_chat', return_value=reply('You asked about git reset. Save your changes first.')) as model:
        answer=ask_llm(question)
    assert answer.startswith('You asked about git reset.')
    model.assert_called_once()
