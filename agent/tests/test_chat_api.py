from fastapi import FastAPI
from fastapi.testclient import TestClient

import chat_api
import graph as g

app = FastAPI()
app.include_router(chat_api.router)
client = TestClient(app)


def test_chat_then_review():
    first = client.post('/chat', json={'message': 'srv-b-014 keeps rebooting'}).json()
    assert first['status'] == 'pending_review'
    blocked = client.post('/chat', json={'message': 'hello again', 'thread_id': first['thread_id']})
    assert blocked.status_code == 409
    done = client.post(f"/chat/{first['thread_id']}/review", json={'approved': True}).json()
    assert done['status'] == 'answered' and 'DSC-101' in done['answer']


def test_review_with_nothing_waiting_is_404():
    assert client.post('/chat/nope/review', json={'approved': True}).status_code == 404


def test_real_app_needs_a_key_for_chat_and_review(monkeypatch):
    from app import app as real_app
    monkeypatch.setenv('AGENT_API_KEYS', 'test-key')
    real = TestClient(real_app)
    assert real.post('/chat', json={'message': 'srv-b-014 keeps rebooting'}).status_code == 401
    assert real.post('/chat/any/review', json={'approved': True}).status_code == 401
    ok = real.post('/chat', json={'message': 'srv-b-014 keeps rebooting'}, headers={'X-API-Key': 'test-key'})
    assert ok.json()['status'] == 'pending_review'


def test_conversation_recovers_after_a_crash(monkeypatch):
    class DownMCP:
        async def get_tools(self):
            raise ConnectionError('down')

    quiet = TestClient(app, raise_server_exceptions=False)
    body = {'message': 'srv-b-014 keeps rebooting', 'thread_id': 'crash'}
    with monkeypatch.context() as broken:
        broken.setattr(g, 'mcp', DownMCP())
        assert quiet.post('/chat', json=body).status_code == 500
    assert quiet.post('/chat', json=body).json()['status'] == 'pending_review'   # not stuck on 409
