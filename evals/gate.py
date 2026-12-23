"""The quality gate: is the newest eval report good enough, and does it match the current code?

    uv run python evals/gate.py

Runs in CI, where there is no Ollama. So it doesn't run the evals: it checks the newest report
committed in evals/reports/. It fails when
  1. the agent, the cases or the help docs changed after that report (run the evals again),
  2. a score is below its floor in thresholds.json, or
  3. a score fell by more than `max_drop` since the report before it.
"""
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "evals" / "reports"
THRESHOLDS = ROOT / "evals" / "thresholds.json"
# everything that changes what the agent answers, or how it is scored
WATCHED = ["agent/graph.py", "agent/ingest.py", "data/docs/*.md", "evals/cases.jsonl", "evals/scoring.py"]


def fingerprint(root: Path = ROOT) -> str:
    """One hash over the watched files: it changes when any of them changes."""
    digest = hashlib.sha256()
    for path in sorted(p for pattern in WATCHED for p in root.glob(pattern)):
        digest.update(path.relative_to(root).as_posix().encode() + b"\0" + path.read_bytes() + b"\0")
    return digest.hexdigest()[:16]


def check(summary: dict, previous: dict | None, rules: dict) -> list[str]:
    """Every reason to fail; an empty list means the gate passes."""
    problems = []
    for name, floor in rules["min"].items():
        value = summary.get(name)
        if value is None or value < floor:
            problems.append(f"{name} is {value}, the floor is {floor}")
        elif previous and previous.get(name) is not None and previous[name] - value > rules["max_drop"]:
            problems.append(f"{name} fell from {previous[name]} to {value}")
    for name, ceiling in rules["max"].items():
        if summary[name] > ceiling:
            problems.append(f"{name} is {summary[name]}, the most allowed is {ceiling}")
    return problems


def main() -> int:
    reports = [json.loads(p.read_text()) for p in REPORTS.glob("*.json")]
    reports.sort(key=lambda r: r["finished"])
    if not reports:
        print("GATE SKIPPED: no eval report yet. Run: uv run python evals/run_evals.py")
        return 0
    newest = reports[-1]
    previous = reports[-2]["summary"] if len(reports) > 1 else None
    problems = check(newest["summary"], previous, json.loads(THRESHOLDS.read_text()))
    if newest["fingerprint"] != fingerprint():
        problems.insert(0, "the agent, cases or docs changed after the newest report: run the evals again")
    for problem in problems:
        print("GATE FAILED:", problem)
    if not problems:
        print(f"GATE PASSED: report finished {newest['finished']}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
