import logging
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import app as api
import security

KEY = "test-key-one"
OTHER_KEY = "test-key-two"
QUESTION = {"question": "server unreachable"}


@pytest.fixture
def client(monkeypatch):
    hit = SimpleNamespace(payload={"source": "dsc-101.md", "chunk": 0}, score=0.7)
    monkeypatch.setattr(api, "answer", lambda question: ("Check port 443 [1].", [hit]))
    monkeypatch.setenv("AGENT_API_KEYS", f"{KEY}, {OTHER_KEY}")
    monkeypatch.setattr(security, "limiter", security.RateLimiter(limit=3, window=60))
    return TestClient(api.app)


def ask(client, key=None, body=QUESTION):
    return client.post("/ask", json=body, headers={"X-API-Key": key} if key else {})


def test_valid_key_gets_an_answer(client):
    response = ask(client, KEY)
    assert response.status_code == 200
    assert response.json()["citation_check"] == "ok, cites [1]"


@pytest.mark.parametrize("key", [None, "wrong", KEY + "x", KEY[:-1]])
def test_missing_or_wrong_key_is_401(client, key):
    assert ask(client, key).status_code == 401


def test_no_keys_set_up_closes_the_api(client, monkeypatch):
    monkeypatch.setenv("AGENT_API_KEYS", " , ")
    assert ask(client, KEY).status_code == 503


def test_too_many_requests_is_429_per_key(client):
    assert [ask(client, KEY).status_code for _ in range(4)] == [200, 200, 200, 429]
    assert 1 <= int(ask(client, KEY).headers["Retry-After"]) <= 60
    assert ask(client, OTHER_KEY).status_code == 200   # one busy key doesn't block another


def test_window_slides():
    now = [0.0]
    limiter = security.RateLimiter(limit=2, window=60, clock=lambda: now[0])
    assert limiter.retry_after("k") == 0
    now[0] = 30
    assert limiter.retry_after("k") == 0
    assert limiter.retry_after("k") == 30   # the first request leaves the window at 60
    now[0] = 60
    assert limiter.retry_after("k") == 0


def test_question_length_is_capped(client):
    assert ask(client, KEY, {"question": "x" * 2001}).status_code == 422


def test_big_body_is_413_even_without_a_key(client):
    assert ask(client, None, {"question": "x" * 20_000}).status_code == 413


def test_body_without_a_length_is_411(client):
    assert client.post("/ask", content=iter([b"{}"]), headers={"X-API-Key": KEY}).status_code == 411


def test_health_needs_no_key(client):
    assert client.get("/health").status_code == 200


def test_key_is_not_in_logs_or_responses(client, caplog):
    caplog.set_level(logging.DEBUG)
    text = "".join(ask(client, key).text for key in (KEY, KEY, KEY, KEY, "wrong-secret"))
    for secret in (KEY, "wrong-secret"):
        assert secret not in text + caplog.text
    assert KEY not in str(security.limiter.requests)
