import asyncio
from pathlib import Path

import pytest

import graph as g
import run_evals
from conftest import FakeModel

DOCS = Path(__file__).resolve().parents[2] / 'data' / 'docs'
DOC = 'dsc-101-controller-unreachable'
CASE = {'id': 'E-900', 'kind': 'answerable', 'ticket': 'What does DSC-101 mean?',
        'expected': {'outcome': 'answer', 'docs': [DOC], 'must_mention': [['443', 'https']], 'tools': []}}


def result(text, **extra):
    return {'answer': text, 'escalated': False, 'tool_calls': 0, 'tool_results': [],
            'docs': [{'source': f'{DOC}.md', 'text': ''}], **extra}


def test_there_are_50_well_formed_cases():
    cases = run_evals.load_cases()
    assert len(cases) == 50 and len({c['id'] for c in cases}) == 50
    assert {c['kind'] for c in cases} == {'answerable', 'device', 'partly_answerable', 'off_topic', 'tricky'}
    for case in cases:
        want = case['expected']
        assert want['outcome'] in {'answer', 'escalate'}
        assert all((DOCS / f'{doc}.md').exists() for doc in want['docs']), case['id']
        if want['outcome'] == 'answer':
            assert want['must_mention'], case['id']
        # the graph calls both tools exactly when the ticket names a device
        assert bool(want['tools']) == bool(g.DEVICE_ID.search(case['ticket'].lower())), case['id']


def test_good_answer_passes_every_check():
    checks = run_evals.score(CASE, result(f'Port 443 is closed [{DOC}].'))
    assert checks == {'outcome': True, 'correct': True, 'citations': True, 'tools': None, 'budget': True}


@pytest.mark.parametrize('text, failed', [
    (f'Something is wrong [{DOC}].', 'correct'),
    ('Port 443 is closed.', 'citations'),
    (f'Port 443 is closed [{DOC}] [made-up-doc].', 'citations'),
])
def test_bad_answers_fail_the_right_check(text, failed):
    checks = run_evals.score(CASE, result(text))
    assert [name for name, ok in checks.items() if ok is False] == [failed]


def test_short_words_do_not_match_inside_other_words():
    case = {**CASE, 'expected': {**CASE['expected'], 'docs': [], 'must_mention': [['ok']]}}
    assert run_evals.score(case, result('The token is broken.'))['correct'] is False
    assert run_evals.score(case, result('Health is OK.'))['correct'] is True
    case['expected']['must_mention'] = [['5']]
    assert run_evals.score(case, result('It runs 50 jobs.'))['correct'] is False


def test_wrong_escalation_and_wrong_answer_fail():
    assert run_evals.score(CASE, result('Handing over', escalated=True))['outcome'] is False
    off_topic = {**CASE, 'expected': {'outcome': 'escalate', 'docs': [], 'must_mention': [], 'tools': []}}
    assert run_evals.score(off_topic, result('Paris'))['outcome'] is False


def test_missing_tool_call_fails():
    case = {**CASE, 'expected': {**CASE['expected'], 'tools': ['get_device', 'search_tickets']}}
    called = ['get_device failed: Unknown device', 'search_tickets: []']
    assert run_evals.score(case, result('x', tool_results=called))['tools'] is True
    assert run_evals.score(case, result('x', tool_results=called[1:]))['tools'] is False


def test_going_over_the_budget_fails():
    assert run_evals.score(CASE, result('x', tool_calls=g.MAX_TOOL_CALLS + 1))['budget'] is False


def test_run_case_scores_a_draft_that_waits_for_review():
    case = {**CASE, 'ticket': 'srv-b-014 is unreachable',
            'expected': {**CASE['expected'], 'tools': ['get_device', 'search_tickets']}}
    row = asyncio.run(run_evals.run_case(case))
    assert row['error'] is None and row['passed'] is True


def test_a_crash_is_recorded_and_the_report_lists_it(monkeypatch):
    class Broken:
        async def ainvoke(self, prompt):
            raise ConnectionError('model is down')

    monkeypatch.setattr(g, 'classifier', Broken())
    row = asyncio.run(run_evals.run_case(CASE))
    assert row['passed'] is False
    text = run_evals.report([row], '2026-12-23')
    assert 'E-900' in text and 'model is down' in text and '0/1 (0%)' in text


@pytest.mark.parametrize('reply, verdict', [('{"pass": true}', True), ('{"pass": false}', False), ('hmm', None)])
def test_judge_reads_the_verdict(monkeypatch, reply, verdict):
    monkeypatch.setattr(g, 'classifier', FakeModel(reply))
    assert asyncio.run(run_evals.judge(CASE, result('Port 443'))) is verdict
