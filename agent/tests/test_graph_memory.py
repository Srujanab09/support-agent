import asyncio

from langgraph.types import Command

import graph as g
from conftest import FakeModel


def ask(thread_id, payload):
    return asyncio.run(g.graph.ainvoke(payload, {'configurable': {'thread_id': thread_id}}))


def test_device_answer_waits_for_review():
    result = ask('t1', {'ticket': 'srv-b-014 keeps rebooting'})
    assert '__interrupt__' in result
    assert 'DSC-101' in result['__interrupt__'][0].value['draft']


def test_approved_draft_is_sent():
    ask('t2', {'ticket': 'srv-b-014 keeps rebooting'})
    result = ask('t2', Command(resume={'approved': True}))
    assert result['approved'] is True and result['escalated'] is False
    assert result['history'][-1].startswith('agent: Roll back')


def test_rejected_draft_escalates_with_the_note():
    ask('t3', {'ticket': 'srv-b-014 keeps rebooting'})
    result = ask('t3', Command(resume={'approved': False, 'note': 'wrong firmware'}))
    assert result['escalated'] is True and 'wrong firmware' in result['reason']


def test_follow_up_remembers_the_device(monkeypatch):
    ask('t4', {'ticket': 'srv-b-014 keeps rebooting'})
    ask('t4', Command(resume={'approved': True}))
    monkeypatch.setattr(g, 'classifier', FakeModel('{"category": "unclear"}'))
    result = ask('t4', {'ticket': 'it is still doing it'})
    assert '__interrupt__' in result                 # not escalated as vague: memory knew the device
    state = g.graph.get_state({'configurable': {'thread_id': 't4'}}).values
    assert state['device_id'] == 'srv-b-014'
    assert len(state['history']) == 3                # customer, agent, customer


def test_how_to_answer_skips_review(monkeypatch):
    monkeypatch.setattr(g, 'classifier', FakeModel('{"category": "how_to"}'))
    result = ask('t5', {'ticket': 'How do I add a server to a group?'})
    assert '__interrupt__' not in result and result['answer'].startswith('Roll back')


def test_next_turn_starts_clean(monkeypatch):
    ask('t6', {'ticket': 'srv-b-014 keeps rebooting'})
    ask('t6', Command(resume={'approved': False, 'note': 'wrong firmware'}))
    monkeypatch.setattr(g, 'classifier', FakeModel('{"category": "how_to"}'))
    result = ask('t6', {'ticket': 'srv-b-014 again'})
    assert (result['escalated'], result['reason'], result['approved']) == (False, None, None)


def test_edited_answer_replaces_the_draft():
    ask('t7', {'ticket': 'srv-b-014 keeps rebooting'})
    result = ask('t7', Command(resume={'approved': True, 'edited_answer': 'Swap the fan.'}))
    assert result['answer'] == 'Swap the fan.' and result['history'][-1] == 'agent: Swap the fan.'
