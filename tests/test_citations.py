from unittest.mock import patch
from types import SimpleNamespace as NS
import pytest
from git_agent.llm.client import ask_llm
from git_agent.llm.citations import citation_errors, repair_messages

CASES = [
 ('What is the difference between git fetch and git pull?', '02-git-basics/sections/remotes.asc#_fetching_and_pulling'),
 ('How can I temporarily save uncommitted changes?', '07-git-tools/sections/stashing-cleaning.asc#_git_stashing'),
 ('What is Git rebase?', '03-git-branching/sections/rebasing.asc#the-basic-rebase'),
]

def response(content='', calls=None):
 return NS(message=NS(content=content,tool_calls=calls),prompt_eval_count=1,eval_count=1)

@pytest.mark.parametrize('question,section', CASES)
@pytest.mark.parametrize('draft', ['Answer without citation.', 'Answer [Pro Git: wrong#id]', 'Answer [Pro Git section]'])
def test_real_ids_required_and_one_repair(question,section,draft):
 calls=[NS(function=NS(name='search_book',arguments={'query':question}))]
 final=f'Correct explanation. [Pro Git: {section}]'
 with patch('git_agent.llm.client.traced_chat',side_effect=[response(calls=calls),response(draft),response(final)]) as chat,patch('git_agent.llm.client.traced_tool_call',return_value=[{'section_id':section,'title':'Book','content':'Actual retrieved evidence.'}]):
  answer,history=ask_llm(question,return_history=True)
 assert final in answer
 assert chat.call_count==3
 repair=chat.call_args.kwargs
 assert repair['tools']==[]
 assert section in repair['messages'][1]['content']
 assert draft in repair['messages'][1]['content']
 assert 'Actual retrieved evidence.' in repair['messages'][1]['content']
 assert history[-1]['content']==final

@pytest.mark.parametrize('answer,expected',[
 ('Text','missing_citation'),('[Pro Git: fake]','unknown_section_id'),
 ('[pro git: book#one]','invalid_citation_format'),
 ('[Pro Git: book#one','invalid_citation_format')])
def test_reason_classification(answer,expected):
 assert any(e.startswith(expected) for e in citation_errors(answer,{'book#one'}))

def test_valid_exact_id():
 assert not citation_errors('[Pro Git: book#one]',{'book#one'})
 assert citation_errors('[Pro Git: book#one ]',{'book#one'})

def test_no_sources_repair_never_invents_ids():
 messages=repair_messages('q','bad [Pro Git: invented]',[],['unknown_section_id'])
 import json
 payload=json.loads(messages[1]['content'])
 assert payload['allowed_citations']==[]
 assert payload['evidence']==[]

def test_repair_runs_even_on_last_step():
 with patch('git_agent.llm.client.MAX_LLM_CALLS',1),patch('git_agent.llm.client.traced_chat',side_effect=[response('Bad [Pro Git: fake]'),response('Bad [Pro Git: fake]')]) as chat:
  answer=ask_llm('Git question')
 assert chat.call_count==2
 assert 'Unable to provide' in answer

def test_literal_section_id_prefix_is_not_an_id():
 section='02-git-basics/sections/remotes.asc#_fetching_and_pulling'
 answer=f'[Pro Git: section_id {section}](#_fetching_and_pulling)'
 assert citation_errors(answer,{section})==['unknown_section_id: section_id '+section]

@pytest.mark.skipif(__import__('os').getenv('RUN_LIVE_CITATIONS') != '1', reason='Requires live Ollama and the indexed Pro Git database')
@pytest.mark.parametrize('question,section', CASES)
def test_live_citations(question,section,tmp_path):
 """No mocks: same agent, real Ollama, read-only database tools."""
 import json
 import re
 calls=[]
 answer=ask_llm(question,allow_execution=False,evidence_log=calls)
 (tmp_path/'answer.json').write_text(json.dumps({'question':question,'answer':answer,'tools':calls},indent=2))
 allowed=set()
 for call in calls:
  result=call['result']
  if call['name']=='search_book' and isinstance(result,list):
   allowed.update(item['section_id'] for item in result)
  elif call['name']=='read_section' and isinstance(result,dict) and 'section_id' in result:
   allowed.add(result['section_id'])
 assert not answer.startswith(('Unable to','Agent stopped:','No relevant'))
 assert not citation_errors(answer,allowed)
 assert re.findall(r'\[Pro Git: ([^\]]+)\]',answer)
 assert section in allowed, 'Expected source was not retrieved'
 print('\nLIVE ANSWER:',answer)

def test_failed_tool_result_cannot_authorize_a_citation():
 import json
 from git_agent.llm.client import get_used_sections
 messages=[{'role':'tool','tool_name':'read_section','content':json.dumps({'section_id':'fake','error':'not found'})}]
 assert get_used_sections(messages)==set()
 assert repair_messages('q','draft',messages,[]) [1]['content'].find('"allowed_citations": []')>=0

@pytest.mark.parametrize('draft', ['Error: here is a technical explanation.',
                                  'Unable to explain, but here is a claim.',
                                  'Hello! Here is an explanation.',
                                  'Вот объяснение.'])
def test_words_cannot_bypass_citations_after_retrieval(draft):
 calls=[NS(function=NS(name='search_book',arguments={'query':'topic'}))]
 with patch('git_agent.llm.client.traced_chat',side_effect=[
     response(calls=calls),response(draft),response('Supported [Pro Git: book#one]')]) as model, \
      patch('git_agent.llm.client.traced_tool_call',return_value=[{'section_id':'book#one','content':'Evidence'}]):
  answer=ask_llm('Hello!')
 assert 'Supported [Pro Git: book#one]' in answer
 assert model.call_count==3


def test_history_alone_does_not_make_citations_mandatory():
 import json
 history=[{'role':'tool','tool_name':'search_book',
           'content':json.dumps([{'section_id':'book#one','content':'Evidence'}])}]
 with patch('git_agent.llm.client.traced_chat',return_value=response('A response without fresh retrieval.')) as model:
  answer=ask_llm('Explain a topic.',history=history)
 assert answer.startswith('A response without fresh retrieval.')
 model.assert_called_once()


def test_failed_read_does_not_require_or_authorize_citation():
 calls=[NS(function=NS(name='read_section',arguments={'section_id':'fake'}))]
 with patch('git_agent.llm.client.traced_chat',side_effect=[response(calls=calls),response('Could not read the section.')]) as model, \
      patch('git_agent.llm.client.traced_tool_call',return_value={'section_id':'fake','error':'not found'}):
  answer=ask_llm('Read this section.')
 assert answer.startswith('Could not read the section.')
 assert model.call_count==2
