import pytest
from fastapi.testclient import TestClient

import app as app_module
import security

client = TestClient(app_module.app)
QUESTION = {"question": "server unreachable"}


@pytest.fixture(autouse=True)
def two_keys(monkeypatch):
    monkeypatch.setenv("API_KEYS", "test-key-a, test-key-b")
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "2")
    monkeypatch.setattr(app_module, "answer", lambda question: ("an answer", []))
    security._requests.clear()


def ask(key=None, body=QUESTION):
    return client.post("/ask", json=body, headers={"X-API-Key": key} if key else {})


def test_valid_key_gets_an_answer():
    response = ask("test-key-a")
    assert response.status_code == 200 and response.json()["answer"] == "an answer"


@pytest.mark.parametrize("key", [None, "wrong", "test-key"])
def test_missing_or_wrong_key_is_401(key):
    assert ask(key).status_code == 401


@pytest.mark.parametrize("path", ["/chat", "/chat/some-thread/review"])
def test_chat_routes_need_a_key_too(path):
    assert client.post(path, json={"message": "hello there", "approved": True}).status_code == 401


def test_health_stays_open():
    assert client.get("/health").status_code == 200


def test_no_configured_keys_refuses_everyone(monkeypatch):
    monkeypatch.setenv("API_KEYS", "")
    assert ask("test-key-a").status_code == 503


def test_rate_limit_is_per_key():
    assert [ask("test-key-a").status_code for _ in range(3)] == [200, 200, 429]
    assert int(ask("test-key-a").headers["retry-after"]) > 0
    assert ask("test-key-b").status_code == 200


def test_rate_limit_ends_after_a_minute(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(security.time, "monotonic", lambda: now[0])
    assert [ask("test-key-a").status_code for _ in range(3)] == [200, 200, 429]
    now[0] += 60
    assert ask("test-key-a").status_code == 200


def test_too_long_input_is_rejected():
    assert ask("test-key-a", {"question": "x" * 2001}).status_code == 422


def test_error_never_repeats_the_key():
    assert "secret-guess" not in ask("secret-guess").text
