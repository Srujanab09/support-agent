from pathlib import Path

import pytest
from pydantic import ValidationError

from scoring import Case, Run, cited_docs, load_cases, mentions, percentile, score, summarize

ROOT = Path(__file__).resolve().parents[2]
DOC = {"source": "dsc-101-controller-unreachable.md", "title": "DSC-101: Can't reach the management controller"}
OTHER = {"source": "jobs-stuck-in-queue.md", "title": "Jobs stay in Queued"}


def case(**changes):
    base = dict(id="E-1", kind="answerable", ticket="t", expect="answer", docs=[DOC["source"]], tools=[],
                must_mention=[["443"], ["vlan", "switch"]], must_not_mention=[], reference="r")
    return Case(**{**base, **changes})


def run(**changes):
    return Run(**{**dict(answer="Port 443 is blocked on the new VLAN [DSC-101].", retrieved=[DOC, OTHER]), **changes})


# the golden set itself

def test_golden_set_is_valid():
    cases = load_cases(ROOT / "evals" / "cases.jsonl")
    assert len(cases) == 50 and len({c.id for c in cases}) == 50 and len({c.ticket for c in cases}) == 50
    assert {c.kind for c in cases} == {"answerable", "partly_answerable", "off_topic", "tricky"}
    for c in cases:
        assert set(c.tools) <= {"get_device", "search_tickets"}, f"{c.id} expects a tool that doesn't exist"
        for doc in c.docs:
            assert (ROOT / "data" / "docs" / doc).exists(), f"{c.id} expects a missing doc {doc}"
        # every ticket the agent should answer must have a source: a doc or a tool
        assert c.expect == "escalate" or c.docs or c.tools, c.id


def test_expected_facts_are_really_in_the_docs():
    """A golden case that asks for a fact the docs don't have would punish a correct agent."""
    for c in load_cases(ROOT / "evals" / "cases.jsonl"):
        if c.docs and c.expect == "answer":
            text = " ".join((ROOT / "data" / "docs" / d).read_text() for d in c.docs)
            for options in c.must_mention:
                assert any(mentions(text, o) for o in options), f"{c.id}: none of {options} is in {c.docs}"


def test_typo_in_a_case_is_an_error():
    with pytest.raises(ValidationError):
        case(must_mentoin=[["x"]])


# scoring

def test_good_answer():
    s = score(case(), run())
    assert s.routed and s.correct and s.citations and s.tools


def test_missing_fact_is_not_correct():
    s = score(case(), run(answer="Port 443 is blocked [DSC-101]."))
    assert s.routed and not s.correct


def test_forbidden_phrase_is_not_correct():
    assert not score(case(must_not_mention=["blocked"]), run()).correct


def test_escalation_right_and_wrong():
    assert score(case(expect="escalate", must_mention=[]), run(escalated=True)).correct
    assert not score(case(expect="escalate", must_mention=[]), run()).correct
    missed = score(case(), run(escalated=True))
    assert not missed.correct and missed.citations is None


def test_crash_fails_everything():
    s = score(case(expect="escalate", must_mention=[]), run(error="timeout"))
    assert not (s.routed or s.correct or s.tools)


@pytest.mark.parametrize("answer, ok", [
    ("443 [DSC-101]", True),
    ("443 [dsc-101-controller-unreachable.md, Jobs stay in Queued]", True),
    ("443", False),                              # cites nothing
    ("443 [Jobs stay in Queued]", False),        # real doc, but not the right one
    ("443 [DSC-101] and [FW-301]", False),       # FW-301 was never retrieved
])
def test_citations(answer, ok):
    assert score(case(), run(answer=answer)).citations is ok


def test_short_citation_does_not_match_by_accident():
    assert cited_docs("[d]", [DOC]) == (set(), {"d"})


def test_tools():
    needs_device = case(tools=["get_device"])
    assert score(needs_device, run(tools=["get_device", "search_tickets"])).tools
    assert not score(needs_device, run(tools=["search_tickets"])).tools
    assert not score(case(), run(tools=["get_device"])).tools      # called without a reason
    assert score(case(), run(tools=["search_tickets"])).tools


def test_mentions_whole_numbers_only():
    assert mentions("Groups of 100 or fewer.", "100")
    assert not mentions("Groups of 1000.", "100") and not mentions("wait 15 minutes", "5")
    assert mentions("Update the Credentials", "credential")


def test_percentile_nearest_rank():
    assert percentile([3, 1, 2, 4], 50) == 2 and percentile([3, 1, 2, 4], 95) == 4 and percentile([7], 50) == 7


def test_summary_counts_both_routing_mistakes():
    cases = [case(), case(expect="escalate", must_mention=[], kind="off_topic")]
    runs = [run(escalated=True, seconds=2, tool_calls=2), run(seconds=4)]
    s = summarize(cases, runs, [score(c, r) for c, r in zip(cases, runs)])
    assert (s["false_escalations"], s["missed_escalations"], s["correct"]) == (1, 1, 0)
    assert s["latency_avg"] == 3 and s["max_tool_calls"] == 2 and s["judge"] is None
    assert s["by_kind"] == {"answerable": 0, "off_topic": 0}
