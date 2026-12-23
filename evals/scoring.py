"""Score one agent run against its golden case. Pure functions: no model, no network.

A golden case is a ticket plus what a good answer must do. `kind` groups the results:
answerable, partly_answerable (the docs cover only half of it), off_topic, tricky.
"""
import math
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, model_validator


class Case(BaseModel):
    model_config = ConfigDict(extra="forbid")  # a typo in a field name is an error, not ignored

    id: str
    kind: Literal["answerable", "partly_answerable", "off_topic", "tricky"]
    ticket: str
    expect: Literal["answer", "escalate"]
    docs: list[str]                 # citing any one of these help docs is right
    tools: list[str]                # MCP tools the agent must call
    must_mention: list[list[str]]   # one phrase from every inner list must appear
    must_not_mention: list[str]
    reference: str                  # what a good answer says; the judge compares against it

    @model_validator(mode="after")
    def answer_cases_need_facts(self):
        if self.expect == "answer" and not self.must_mention:
            raise ValueError(f"{self.id}: an answer case needs must_mention")
        return self


class Run(BaseModel):
    """What the agent did with one ticket."""
    answer: str = ""
    escalated: bool = False
    retrieved: list[dict] = []      # help-doc payloads: source, title, ...
    tools: list[str] = []
    tool_calls: int = 0
    seconds: float = 0.0
    tokens: int = 0
    error: str | None = None


class Score(BaseModel):
    """None means the check doesn't apply to this case, so it isn't counted."""
    routed: bool                    # answered or escalated, whichever was right
    correct: bool                   # routed right, and the answer has the needed facts
    citations: bool | None = None
    tools: bool
    judge: bool | None = None
    judge_reason: str = ""


def load_cases(path: Path) -> list[Case]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [Case.model_validate_json(line) for line in lines if line.strip()]


def cited_docs(answer: str, retrieved: list[dict]) -> tuple[set[str], set[str]]:
    """Match each [citation] to a retrieved doc. Returns (doc files cited, citations that match none).

    [DSC-101], [dsc-101-controller-unreachable.md] and [Jobs stay in Queued] are all fine.
    """
    good, bad = set(), set()
    for group in re.findall(r"\[([^\[\]]+)\]", answer):
        for cite in (part.strip().lower().removesuffix(".md") for part in group.split(",")):
            matches = {d["source"] for d in retrieved
                       if len(cite) >= 4 and (d["source"].lower().startswith(cite)
                                              or d.get("title", "").lower().startswith(cite))}
            good |= matches
            if not matches:
                bad.add(cite)
    return good, bad


def mentions(text: str, phrase: str) -> bool:
    """Is the phrase in the text, ignoring case? "100" is not found inside "1000"."""
    pattern = re.escape(phrase.lower())
    if phrase[0].isdigit():
        pattern = r"(?<!\d)" + pattern
    if phrase[-1].isdigit():
        pattern += r"(?!\d)"
    return re.search(pattern, text.lower()) is not None


def score(case: Case, run: Run) -> Score:
    if run.error:
        return Score(routed=False, correct=False, tools=False)
    routed = run.escalated == (case.expect == "escalate")
    facts = (all(any(mentions(run.answer, p) for p in options) for options in case.must_mention)
             and not any(mentions(run.answer, p) for p in case.must_not_mention))
    citations = None
    if case.expect == "answer" and not run.escalated:
        good, bad = cited_docs(run.answer, run.retrieved)
        citations = not bad and (not case.docs or bool(good & set(case.docs)))
    # get_device must be called exactly when the case needs it; search_tickets is harmless extra
    tools = set(case.tools) <= set(run.tools) and ("get_device" in run.tools) == ("get_device" in case.tools)
    return Score(routed=routed, correct=routed and (case.expect == "escalate" or facts),
                 citations=citations, tools=tools)


def share(values: list[bool | None]) -> float | None:
    counted = [v for v in values if v is not None]
    return round(sum(counted) / len(counted), 3) if counted else None


def percentile(values: list[float], p: float) -> float:
    """Nearest rank: the smallest value with at least p% of the values at or below it."""
    ordered = sorted(values)
    ordered = sorted(values)
    return ordered[max(1, math.ceil(len(ordered) * p / 100)) - 1]


def summarize(cases: list[Case], runs: list[Run], scores: list[Score]) -> dict:
    seconds = [r.seconds for r in runs]
    return {
        "cases": len(cases),
        "correct": share([s.correct for s in scores]),
        "routing": share([s.routed for s in scores]),
        "citations": share([s.citations for s in scores]),
        "tools": share([s.tools for s in scores]),
        "judge": share([s.judge for s in scores]),
        # the two routing mistakes are not equally bad: a missed escalation is a made-up answer
        "missed_escalations": sum(c.expect == "escalate" and not r.escalated and not r.error
                                  for c, r in zip(cases, runs)),
        "false_escalations": sum(c.expect == "answer" and r.escalated for c, r in zip(cases, runs)),
        "errors": sum(r.error is not None for r in runs),
        "max_tool_calls": max(r.tool_calls for r in runs),
        "latency_avg": round(sum(seconds) / len(seconds), 1),
        "latency_p50": round(percentile(seconds, 50), 1),
        "latency_p95": round(percentile(seconds, 95), 1),
        "tokens": sum(r.tokens for r in runs),
        "by_kind": {kind: share([s.correct for c, s in zip(cases, scores) if c.kind == kind])
                    for kind in dict.fromkeys(c.kind for c in cases)},
    }
