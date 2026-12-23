"""The whole harness with fake models, search and tools: no Ollama, Qdrant or MCP server."""
import asyncio
import json
from types import SimpleNamespace

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

import run_evals
from scoring import Case, Run

DOC = {"source": "dsc-101-controller-unreachable.md", "title": "DSC-101: Can't reach the management controller"}


def fake_model(reply):
    def forever():
        while True:
            yield AIMessage(reply, usage_metadata={"input_tokens": 90, "output_tokens": 10, "total_tokens": 100},
                            response_metadata={"model_name": "fake"})
    return GenericFakeChatModel(messages=forever())


class FakeTool:
    def __init__(self, name):
        self.name = name

    async def ainvoke(self, args):
        if args.get("deviceId") == "srv-z-999":
            raise ValueError("Unknown device: srv-z-999")
        return "ok"


class Fakes:
    async def aembed_query(self, text):
        return [0.0]

    def query_points(self, *args, **kwargs):
        return SimpleNamespace(points=[SimpleNamespace(score=0.8, payload=DOC)])

    async def get_tools(self):
        return [FakeTool("get_device"), FakeTool("search_tickets")]


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    for name in ("embedder", "qdrant", "mcp"):
        monkeypatch.setattr(run_evals.agent, name, Fakes())
    monkeypatch.setattr(run_evals.agent, "classifier", fake_model('{"category": "device"}'))
    llm = fake_model("Check port 443 [DSC-101].")
    object.__setattr__(llm, "model", "fake")
    monkeypatch.setattr(run_evals.agent, "llm", llm)


def case(ticket="srv-b-014 is unreachable", **changes):
    return Case(**{**dict(id="E-1", kind="answerable", ticket=ticket, expect="answer", docs=[DOC["source"]],
                          tools=["get_device"], must_mention=[["443"]], must_not_mention=[], reference="r"), **changes})


def test_run_case_reads_the_graph_state():
    run = asyncio.run(run_evals.run_case(case()))
    assert run.error is None and run.answer == "Check port 443 [DSC-101]." and not run.escalated
    assert run.tools == ["get_device", "search_tickets"] and run.tool_calls == 2
    assert run.retrieved[0]["source"] == DOC["source"]
    assert run.tokens == 200  # classify + answer


def test_failed_tool_call_still_counts_as_called():
    assert "get_device" in asyncio.run(run_evals.run_case(case("Is srv-z-999 ok?"))).tools


def test_crash_is_recorded_and_the_run_goes_on(monkeypatch):
    monkeypatch.setattr(run_evals.agent, "embedder", None)
    runs, scores = asyncio.run(run_evals.evaluate([case()], None))
    assert "AttributeError" in runs[0].error and not scores[0].correct


def test_stops_when_nothing_works(monkeypatch):
    monkeypatch.setattr(run_evals.agent, "embedder", None)
    with pytest.raises(SystemExit, match="Are Ollama"):
        asyncio.run(run_evals.evaluate([case()] * 5, None))


def test_verdicts():
    assert run_evals.parse_verdict('{"verdict": "Correct", "reason": "same"}') == (True, "correct: same")
    assert run_evals.parse_verdict('{"verdict": "partly"}')[0] is False
    for unreadable in ("not json", "[]", "{}", '{"verdict": "great"}'):
        assert run_evals.parse_verdict(unreadable)[0] is None


def test_full_run_writes_a_report_and_never_overwrites(monkeypatch, tmp_path, capsys):
    cases = tmp_path / "cases.jsonl"
    cases.write_text(case().model_dump_json() + "\n" + case("a | b\nc", id="E-2", expect="escalate", must_mention=[]).model_dump_json())
    monkeypatch.setattr(run_evals, "CASES", cases)
    monkeypatch.setattr(run_evals, "REPORTS", tmp_path / "reports")
    monkeypatch.setattr(run_evals, "ROOT", tmp_path)
    monkeypatch.setattr(run_evals, "ChatOllama", lambda **kw: fake_model('{"verdict": "correct", "reason": "ok"}'))
    monkeypatch.setattr("sys.argv", ["run_evals.py"])
    run_evals.main()
    run_evals.main()
    files = sorted(p.name for p in (tmp_path / "reports").iterdir())
    assert len(files) == 4
    data = json.loads(next((tmp_path / "reports").glob("*.json")).read_text())
    assert data["summary"]["correct"] == 0.5 and data["summary"]["judge"] == 1.0
    report = next((tmp_path / "reports").glob("*.md")).read_text()
    assert "| Correct | 50% |" in report and "a / b c" in report and "**E-2**" in report


def test_judge_failure_is_not_counted():
    broken = SimpleNamespace()
    assert asyncio.run(run_evals.judge_answer(broken, case(), Run(answer="x")))[0] is None
