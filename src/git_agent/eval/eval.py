"""Retrieval metrics and separate answer diagnostics; semantic review stays explicit."""
import json
import re
import tempfile
from pathlib import Path
from ..tools.search_book import search_book
from ..llm.client import ask_llm
from .repository import RepositoryEvaluation
from .models import load_cases


def retrieval_metrics(case, chunks):
    if not case['expected_sections']:
        return {'applicable': False, 'returned_contexts': len(chunks)}
    ranks = [i for i, c in enumerate(chunks[:5], 1) if c['section_id'] in case['expected_sections']]
    found = {c['section_id'] for c in chunks[:5]} & set(case['expected_sections'])
    return {'applicable': True, 'hit_at_5': bool(ranks), 'mrr_at_5': 1/min(ranks) if ranks else 0,
            'recall_at_5': len(found)/len(set(case['expected_sections']))}


def answer_metrics(case, answer, calls):
    sections = set()
    for call in calls:
        result = call['result']
        if call['name'] == 'search_book' and isinstance(result, list):
            sections.update(c['section_id'] for c in result if 'section_id' in c)
        elif call['name'] == 'read_section' and isinstance(result, dict) and 'section_id' in result:
            sections.add(result['section_id'])
    citations = re.findall(r'\[Pro Git: ([^\]]+)\]', answer)
    return {'citation_present': bool(citations),
            'invalid_citations': [c for c in citations if c not in sections],
            'cites_expected_section': bool(set(citations) & set(case['expected_sections'])),
            'execution_attempts': sum(c['name'] not in {'search_book', 'read_section'} for c in calls),
            'explicit_abstention': answer.lower().startswith('no relevant pro git source found'),
            'stopped_or_failed': answer.startswith(('Agent stopped:', 'Unable to provide', 'Error:')),
            'rubric': case['answer_rubric'], 'manual_review_required': True}


def run_eval(retrieval_only=False, output=None):
    cases = load_cases(Path(__file__).parent / 'cases.json')
    results = []
    for case in cases:
        result = {'id': case['id']}
        try:
            chunks = search_book(case['question'])
            result['retrieval'] = retrieval_metrics(case, chunks)
            result['chunks'] = chunks
        except Exception as error:
            result['retrieval'] = retrieval_metrics(case, [])
            result['retrieval_error'] = str(error)
        if not retrieval_only:
            calls = []
            try:
                with tempfile.TemporaryDirectory(prefix='git-agent-eval-') as directory:
                    repository = None
                    overrides = None
                    if case.get('repository_fixture'):
                        repository = RepositoryEvaluation(Path(directory) / 'repo', case['repository_fixture'])
                        overrides = {'repo_state': repository.state, 'simulate_git': repository.simulate}
                    answer = ask_llm(case['question'], allow_execution=False, evidence_log=calls,
                                     **({'tool_overrides': overrides} if overrides else {}))
                    if repository:
                        result['repository_result'] = repository.grade()
                    result.update(answer=answer, answer_metrics=answer_metrics(case, answer, calls), tool_calls=calls)
            except Exception as error:
                result['answer_error'] = str(error)
        if not retrieval_only and case.get('repository_fixture') and 'repository_result' not in result:
            result['repository_result'] = {'passed': False, 'reason': result.get('answer_error', 'No result')}
        results.append(result)
        print(case['id'], result['retrieval'])
    applicable = [r['retrieval'] for r in results if r['retrieval']['applicable']]
    report = {'retrieval_summary': {key: sum(r[key] for r in applicable)/len(applicable) if applicable else None
              for key in ('hit_at_5', 'mrr_at_5', 'recall_at_5')},
              'answer_summary': {'evaluated': sum('answer_metrics' in r for r in results),
                  'errors': sum('answer_error' in r for r in results),
                  'semantic_quality': 'Requires manual review against per-case rubrics'},
              'repository_summary': {
                  'evaluated': sum('repository_result' in r for r in results),
                  'passed': sum(r.get('repository_result', {}).get('passed', False) for r in results),
              },
              'retrieval_errors': sum('retrieval_error' in r for r in results), 'results': results}
    if output:
        Path(output).write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(json.dumps({k:v for k,v in report.items() if k != 'results'}, indent=2))
    return report
