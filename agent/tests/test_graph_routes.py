from graph import MIN_SCORE, route_after_retrieve, route_after_tools


def test_vague_ticket_escalates():
    assert route_after_retrieve({'category': 'unclear', 'docs': [{'score': 0.9}]}) == 'escalate'


def test_device_ticket_calls_tools():
    assert route_after_retrieve({'category': 'how_to', 'device_id': 'srv-b-014', 'docs': []}) == 'call_tools'


def test_weak_docs_escalate():
    assert route_after_retrieve({'category': 'how_to', 'docs': [{'score': MIN_SCORE - 0.1}]}) == 'escalate'


def test_strong_docs_answer():
    assert route_after_retrieve({'category': 'how_to', 'docs': [{'score': MIN_SCORE + 0.1}]}) == 'answer'


def test_budget_hit_escalates():
    assert route_after_tools({'budget_hit': True}) == 'escalate'
