"""Tests for the eval harness itself. No Ollama, Qdrant or MCP needed."""
import asyncio
import json
from collections import Counter

import pytest

import run_evals as ev

DOC = {"source": "dsc-101-controller-unreachable.md", "title": "DSC-101: Can't reach the management controller"}
API_DOC = {"source": "api-listing-devices.md", "title": "Listing devices with the API"}


def case(**changes) -> ev.Case:
    base = dict(id="E-900", kind="answerable", ticket="What is DSC-101?", outcome="answer",
                docs=[DOC["source"]], facts=[["443"]], forbidden=[], tools=[], note="")
    return ev.Case(**(base | changes))


def state(**changes) -> dict:
    return {"answer": "Open port 443 [DSC-101].", "docs": [DOC, API_DOC], "escalated": False,
            "tool_results": [], "tool_calls": 0} | changes


def score(c, s):
    return ev.score(c, s, max_tool_calls=5)


# --- the case file ---

def test_case_file_has_50_unique_cases_of_every_kind():
    cases = ev.load_cases()
    assert len({c.id for c in cases}) == len({c.ticket for c in cases}) == len(cases) == 50
    assert Counter(c.kind for c in cases) == {"answerable": 24, "partly_answerable": 10, "off_topic": 8, "tricky": 8}


def test_expected_docs_exist_and_contain_the_expected_facts():
    for c in ev.load_cases():
        text = "\n".join((ev.DOCS / d).read_text(encoding="utf-8") for d in c.docs)
        for group in c.facts:
            if c.docs and "get_device" not in c.tools:   # device facts come from the tool
                assert any(ev.contains(text, p) for p in group), f"{c.id}: {group} isn't in {c.docs}"


def test_escalation_cases_expect_no_docs_or_facts():
    assert all(not c.docs and not c.facts for c in ev.load_cases() if c.outcome == "escalate")


# --- scoring ---

def test_good_answer_passes_everything():
    result = score(case(), state())
    assert result["problems"] == []
    assert all(result[m] for m in ev.METRICS)


def test_missing_fact_and_forbidden_phrase_fail_correctness():
    assert score(case(facts=[["vlan"]]), state())["correctness"] is False
    assert score(case(forbidden=["open port"]), state())["correctness"] is False


def test_numbers_match_whole_words_only():
    assert ev.contains("up to 5 jobs", "5")
    assert not ev.contains("wait 15 or 50 minutes", "5")
    assert ev.contains("Update the credentials", "credential")


@pytest.mark.parametrize("mark, good", [
    ("DSC-101", True), ("dsc-101-controller-unreachable.md", True), ("DSC-101: Can't reach the management controller", True),
    ("Listing devices with the API", False),   # retrieved, but not the doc that answers this
    ("DSC-102", False), ("DSC-101, JOB-999", False),
])
def test_citations(mark, good):
    assert score(case(), state(answer=f"Open port 443 [{mark}]."))["citations"] is good


def test_no_citation_fails():
    assert score(case(), state(answer="Open port 443."))["citations"] is False


def test_wrong_escalation_fails_and_citations_do_not_apply():
    result = score(case(), state(escalated=True, answer="Handing this ticket to a person."))
    assert (result["escalation"], result["correctness"], result["citations"]) == (False, False, None)


def test_off_topic_must_escalate():
    off_topic = case(kind="off_topic", ticket="Capital of France?", outcome="escalate", docs=[], facts=[])
    assert score(off_topic, state(escalated=True))["correctness"] is True
    assert score(off_topic, state(answer="Paris"))["correctness"] is False


def test_tool_use():
    device = case(ticket="srv-b-014 shows DSC-101", tools=["get_device"])
    assert score(device, state())["tool_use"] is False
    assert score(device, state(tool_results=["get_device: {}"], tool_calls=1))["tool_use"] is True
    assert score(device, state(tool_results=["get_device failed: unknown"], tool_calls=1))["tool_use"] is True
    assert score(device, state(tool_results=["get_device: {}"], tool_calls=6))["tool_use"] is False
    assert score(case(), state(tool_results=["get_device: {}"], tool_calls=1))["tool_use"] is False


# --- running, reporting and the gate ---

class FakeGraph:
    def __init__(self, result):
        self.result, self.configs = result, []

    async def ainvoke(self, payload, config):
        self.configs.append(config)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


class FakeJudge:
    def __init__(self, reply):
        self.reply, self.prompt = reply, None

    def with_structured_output(self, schema):
        return self

    async def ainvoke(self, prompt):
        self.prompt = prompt
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


def run(graph, c=None, judge=None):
    return asyncio.run(ev.run_case(graph, c or case(), 5, judge))


def test_each_case_runs_in_its_own_thread():
    graph = FakeGraph(state())
    run(graph), run(graph)
    assert len({c["configurable"]["thread_id"] for c in graph.configs}) == 2


def test_crash_is_a_failed_case():
    result = run(FakeGraph(ConnectionError("down")))
    assert result["correctness"] is False and "crashed: ConnectionError" in result["problems"][0]


def test_judge_sees_the_evidence_and_can_fail_an_answer():
    judge = FakeJudge(ev.Verdict(reason="Not in the docs", passed=False))
    result = run(FakeGraph(state()), judge=judge)
    assert result["judge"] is False and "judge: Not in the docs" in result["problems"]
    assert "over HTTPS on port 443" in judge.prompt


def test_broken_judge_gives_no_score():
    assert run(FakeGraph(state()), judge=FakeJudge(ValueError("bad json")))["judge"] is None


def test_summary_and_report():
    results = [run(FakeGraph(state())), run(FakeGraph(state(answer="No idea | sorry")))]
    results[0] |= {"tokens_in": 1_000_000, "tokens_out": 500_000, "seconds": 1.0}
    results[1]["seconds"] = 3.0
    summary = ev.summarize(results, price_in=1, price_out=2)
    assert (summary["correctness"], summary["median_seconds"], summary["p95_seconds"], summary["cost"]) == (0.5, 2, 3, 2)
    text = ev.report(results, summary, "some-model", None)
    assert "| correctness | 50% | 50% |" in text and "Cases to look at (1)" in text


def test_gate_allows_small_drops_only():
    baseline = {"scores": {m: 0.80 for m in ev.METRICS}}
    summary = {m: 0.80 for m in ev.METRICS}
    assert ev.regressions(summary | {"citations": 0.75}, baseline) == []
    assert ev.regressions(summary | {"citations": 0.74}, baseline) == ["citations: 80% -> 74%"]


def test_gate_without_a_baseline_stops(monkeypatch, tmp_path):
    monkeypatch.setattr(ev, "BASELINE", tmp_path / "none.json")
    assert asyncio.run(ev.main(ev.parse_args(["--gate"]))) == 2


def test_gate_needs_the_full_run():
    with pytest.raises(SystemExit):
        ev.parse_args(["--gate", "--ids", "E-001"])


def test_case_file_is_one_json_object_per_line():
    for line in ev.CASES.read_text(encoding="utf-8").splitlines():
        assert set(json.loads(line)) == set(ev.Case.model_fields)
