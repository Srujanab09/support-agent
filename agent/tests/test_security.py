"""The secured /ask route. No Ollama or Qdrant needed: answer() is faked."""
import logging

import pytest
from fastapi.testclient import TestClient

import app as app_module
import security

KEY = "test-key-one"
OTHER_KEY = "test-key-two"
QUESTION = {"question": "server unreachable"}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("API_KEYS", f"{KEY}, {OTHER_KEY}")
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "3")
    monkeypatch.setattr(security, "limiter", security.RateLimiter())  # fresh counts per test
    monkeypatch.setattr(app_module, "answer", lambda q: ("Check port 443.", []))
    return TestClient(app_module.app)


def ask(client, key=KEY, body=QUESTION):
    return client.post("/ask", json=body, headers={"X-API-Key": key} if key else {})


def test_no_key_and_wrong_key_get_401(client):
    assert ask(client, key=None).status_code == 401
    assert ask(client, key="wrong").status_code == 401


def test_valid_key_gets_an_answer(client):
    resp = ask(client)
    assert resp.status_code == 200 and resp.json()["answer"] == "Check port 443."


def test_no_configured_keys_fails_closed(client, monkeypatch):
    monkeypatch.setenv("API_KEYS", " , ")
    assert ask(client, key="").status_code == 503
    assert ask(client).status_code == 503


def test_too_many_requests_get_429_per_key(client):
    assert [ask(client).status_code for _ in range(4)] == [200, 200, 200, 429]
    assert int(ask(client).headers["Retry-After"]) >= 1
    assert ask(client, key=OTHER_KEY).status_code == 200  # the other client is not affected


def test_wrong_keys_do_not_use_up_the_limit(client):
    for _ in range(5):
        ask(client, key="wrong")
    assert ask(client).status_code == 200


def test_window_slides():
    now = [0.0]
    limiter = security.RateLimiter(clock=lambda: now[0])
    assert limiter.retry_after("a", limit=1) == 0
    now[0] = 45
    assert limiter.retry_after("a", limit=1) == 15
    now[0] = 60
    assert limiter.retry_after("a", limit=1) == 0


def test_input_size_is_capped(client):
    assert ask(client, body={"question": "x" * 2001}).status_code == 422
    assert ask(client, body={"question": "x" * 20_000}).status_code == 413
    chunked = client.post("/ask", content=iter([b"{}"]), headers={"X-API-Key": KEY})
    assert chunked.status_code == 411


def test_health_needs_no_key(client):
    assert client.get("/health").status_code == 200


def test_key_is_never_logged_or_returned(client, caplog):
    caplog.set_level(logging.DEBUG)
    for resp in [ask(client) for _ in range(4)] + [ask(client, key="wrong-key")]:
        assert KEY not in resp.text and "wrong-key" not in resp.text
    assert KEY not in caplog.text and "wrong-key" not in caplog.text
