import asyncio

from langgraph.types import Command

import graph as g
from conftest import FakeModel


def ask(thread_id, payload):
    return asyncio.run(g.graph.ainvoke(payload, {'configurable': {'thread_id': thread_id}}))


def test_device_answer_waits_for_review():
    result = ask('t1', {'ticket': 'srv-b-014 is unreachable'})
    assert '__interrupt__' in result
    assert 'dsc-101' in result['__interrupt__'][0].value['draft']


def test_approved_draft_is_sent():
    ask('t2', {'ticket': 'srv-b-014 is unreachable'})
    result = ask('t2', Command(resume={'approved': True}))
    assert result['approved'] is True and result['escalated'] is False
    assert result['history'][-1].startswith('agent: Check port 443')


def test_edited_draft_replaces_the_answer():
    ask('t3', {'ticket': 'srv-b-014 is unreachable'})
    result = ask('t3', Command(resume={'approved': True, 'edited_answer': 'Call the network team.'}))
    assert result['answer'] == 'Call the network team.'


def test_rejected_draft_escalates_with_the_note():
    ask('t4', {'ticket': 'srv-b-014 is unreachable'})
    result = ask('t4', Command(resume={'approved': False, 'note': 'wrong port'}))
    assert result['escalated'] is True and 'wrong port' in result['reason']


def test_follow_up_remembers_the_device_and_the_conversation(monkeypatch):
    ask('t5', {'ticket': 'srv-b-014 is unreachable'})
    ask('t5', Command(resume={'approved': False, 'note': 'wrong port'}))
    monkeypatch.setattr(g, 'classifier', FakeModel('{"category": "unclear"}'))
    result = ask('t5', {'ticket': 'it is still doing it'})
    assert '__interrupt__' in result                 # not escalated as vague: memory knew the device
    state = g.graph.get_state({'configurable': {'thread_id': 't5'}}).values
    assert state['device_id'] == 'srv-b-014'
    assert state['reason'] is None and state['escalated'] is False   # last turn's result was cleared
    assert len(state['history']) == 3                # customer, agent, customer
    assert 'customer: srv-b-014 is unreachable' in g.llm.prompts[-1]


def test_threads_do_not_share_memory(monkeypatch):
    ask('t6', {'ticket': 'srv-b-014 is unreachable'})
    monkeypatch.setattr(g, 'classifier', FakeModel('{"category": "unclear"}'))
    result = ask('t7', {'ticket': 'it is still doing it'})
    assert result['escalated'] is True and result['device_id'] is None


def test_how_to_answer_skips_review(monkeypatch):
    monkeypatch.setattr(g, 'classifier', FakeModel('{"category": "how_to"}'))
    result = ask('t8', {'ticket': 'How do I fix a port problem?'})
    assert '__interrupt__' not in result and result['answer'].startswith('Check port 443')
