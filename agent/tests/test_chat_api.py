from fastapi import FastAPI
from fastapi.testclient import TestClient

import chat_api

app = FastAPI()
app.include_router(chat_api.router)
client = TestClient(app)


def test_chat_then_review():
    first = client.post('/chat', json={'message': 'srv-b-014 is unreachable'}).json()
    assert first['status'] == 'pending_review'
    blocked = client.post('/chat', json={'message': 'hello again', 'thread_id': first['thread_id']})
    assert blocked.status_code == 409
    done = client.post(f"/chat/{first['thread_id']}/review", json={'approved': True}).json()
    assert done['status'] == 'answered' and 'dsc-101' in done['answer']


def test_review_with_nothing_waiting_is_404():
    assert client.post('/chat/nope/review', json={'approved': True}).status_code == 404
