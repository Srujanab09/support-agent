"""Score the LangGraph agent on the cases in evals/cases.jsonl and write a report.

Needs Ollama, plus Qdrant (with the docs indexed) and the MCP server. From the repo root:
    uv run python evals/run_evals.py                    # all 50 cases -> evals/reports/<date>.md
    uv run python evals/run_evals.py --limit 10         # a quick look
    uv run python evals/run_evals.py --judge            # also ask a model to grade each answer
    uv run python evals/run_evals.py --min-pass 0.8     # exit 1 below 80%, for a CI gate
"""
import argparse
import asyncio
import json
import re
import statistics
import sys
import time
import uuid
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'agent'))

from langchain_core.callbacks import UsageMetadataCallbackHandler  # noqa: E402

import graph as g  # noqa: E402

CASES = ROOT / 'evals' / 'cases.jsonl'
REPORTS = ROOT / 'evals' / 'reports'
CHECKS = ('outcome', 'correct', 'citations', 'tools', 'budget')
CITATION = re.compile(r'\[([a-z0-9][a-z0-9-]+)\]', re.IGNORECASE)


def load_cases(path: Path = CASES) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]


def tools_called(result: dict) -> set[str]:
    """call_tools writes 'get_device: ...' or 'get_device failed: ...' for each call."""
    return {re.split(r'[: ]', line, maxsplit=1)[0] for line in result.get('tool_results', [])}


def score(case: dict, result: dict) -> dict[str, bool | None]:
    """One True or False per check. None means the check does not apply to this case."""
    want = case['expected']
    draft = result['__interrupt__'][0].value['draft'] if '__interrupt__' in result else None
    text = draft or result.get('answer', '')          # a draft waiting for review counts as an answer
    outcome = 'escalate' if result.get('escalated') else 'answer'
    checks: dict[str, bool | None] = dict.fromkeys(CHECKS)
    checks['outcome'] = outcome == want['outcome']
    checks['budget'] = result.get('tool_calls', 0) <= g.MAX_TOOL_CALLS
    if want['tools']:   # an extra ticket search is harmless, a missing lookup is not
        checks['tools'] = set(want['tools']) <= tools_called(result)
    if want['outcome'] == 'answer':
        answered = outcome == 'answer'
        # every group needs at least one of its words; endings may differ (credential/credentials), numbers may not
        checks['correct'] = answered and all(
            any(re.search(rf'(?<!\w){re.escape(word)}(?!\d)', text, re.IGNORECASE) for word in group)
            for group in want['must_mention'])
        if want['docs']:
            cited = {c.lower() for c in CITATION.findall(text)}
            retrieved = {g.doc_id(doc) for doc in result.get('docs', [])}
            # cites a right doc, and nothing that was not retrieved (a made-up source)
            checks['citations'] = answered and bool(cited & set(want['docs'])) and cited <= retrieved
    return checks


async def judge(case: dict, result: dict) -> bool | None:
    """LLM-as-judge: is the answer supported by its evidence? None if the reply is unusable.

    The judge is the same local model that wrote the answer, so treat it as a hint, not proof.
    """
    if result.get('escalated'):
        return None
    text = result['__interrupt__'][0].value['draft'] if '__interrupt__' in result else result.get('answer', '')
    evidence = '\n\n'.join([doc.get('text', '') for doc in result.get('docs', [])] + result.get('tool_results', []))
    reply = await g.classifier.ainvoke(
        'Is every claim in the answer supported by the evidence, and does it address the ticket? '
        'Reply with JSON like {"pass": true}.\n\n'
        f'Ticket: {case["ticket"]}\n\nEvidence:\n{evidence}\n\nAnswer:\n{text}')
    try:
        verdict = json.loads(reply.content).get('pass')
    except (json.JSONDecodeError, AttributeError):
        return None
    return verdict if isinstance(verdict, bool) else None


async def run_case(case: dict, use_judge: bool = False) -> dict:
    usage = UsageMetadataCallbackHandler()
    config = {'configurable': {'thread_id': f'eval-{uuid.uuid4().hex}'}, 'callbacks': [usage]}
    row = {'id': case['id'], 'kind': case['kind'], 'checks': {}, 'judge': None, 'error': None}
    start = time.perf_counter()
    try:
        result = await g.graph.ainvoke({'ticket': case['ticket']}, config)
        row['seconds'] = time.perf_counter() - start      # before the judge, so its time does not count
        row['checks'] = score(case, result)
        if use_judge:
            row['judge'] = await judge(case, result)
    except Exception as err:  # one broken case must not lose the other 49
        row.setdefault('seconds', time.perf_counter() - start)
        row['error'] = f'{type(err).__name__}: {err}'
    row['tokens_in'] = sum(u['input_tokens'] for u in usage.usage_metadata.values())
    row['tokens_out'] = sum(u['output_tokens'] for u in usage.usage_metadata.values())
    row['passed'] = not row['error'] and all(ok is not False for ok in row['checks'].values())
    return row


def _share(values: list[bool]) -> str:
    return f'{sum(values)}/{len(values)} ({sum(values) / len(values):.0%})' if values else 'n/a'


def report(rows: list[dict], day: str) -> str:
    seconds = sorted(row['seconds'] for row in rows)
    p95 = seconds[min(len(seconds) - 1, int(len(seconds) * 0.95))]
    lines = [f'# Eval report {day}', '',
             f'Model `{g.CHAT_MODEL}`, MIN_SCORE {g.MIN_SCORE}, tool budget {g.MAX_TOOL_CALLS}, {len(rows)} cases.', '',
             '| Measure | Result |', '| --- | --- |',
             f"| **Cases passed (every check)** | **{_share([row['passed'] for row in rows])}** |"]
    for check in CHECKS:
        # a case that crashed failed every check, so it counts against each one
        values = [bool(row['checks'].get(check)) for row in rows if row['error'] or row['checks'].get(check) is not None]
        lines.append(f'| {check} | {_share(values)} |')
    judged = [row['judge'] for row in rows if row['judge'] is not None]
    if judged:
        lines.append(f'| judge: supported by the evidence | {_share(judged)} |')
    lines += [f'| Latency: median / p95 | {statistics.median(seconds):.1f} s / {p95:.1f} s |',
              f"| Tokens: in / out | {sum(r['tokens_in'] for r in rows)} / {sum(r['tokens_out'] for r in rows)} |",
              '| Cost | $0 (local models) |', '',
              '## By kind', '', '| Kind | Passed |', '| --- | --- |']
    for kind in Counter(row['kind'] for row in rows):
        lines.append(f"| {kind} | {_share([row['passed'] for row in rows if row['kind'] == kind])} |")
    lines += ['', '## Failures', '']
    failed = [row for row in rows if not row['passed']]
    if not failed:
        lines.append('None.')
    for row in failed:
        why = row['error'] or 'failed ' + ', '.join(name for name, ok in row['checks'].items() if ok is False)
        lines.append(f"- **{row['id']}** ({row['kind']}): {why}")
    return '\n'.join(lines) + '\n'


async def main() -> int:
    parser = argparse.ArgumentParser(description='Score the agent on the eval cases.')
    parser.add_argument('--limit', type=int, help='run only the first N cases')
    parser.add_argument('--judge', action='store_true', help='also grade answers with a model')
    parser.add_argument('--min-pass', type=float, default=0.0, help='exit 1 if the pass rate is lower, e.g. 0.8')
    args = parser.parse_args()
    rows = []
    for case in load_cases()[:args.limit]:   # one at a time, so latency is per ticket and not a queue
        row = await run_case(case, args.judge)
        rows.append(row)
        print(f"{row['id']} {'pass' if row['passed'] else 'FAIL'} {row['seconds']:.1f}s {row['error'] or ''}")
    if not rows or all(row['error'] for row in rows):
        print('No case ran. Are Ollama, Qdrant and the MCP server up? No report written.')
        return 1
    day = date.today().isoformat()
    REPORTS.mkdir(parents=True, exist_ok=True)
    path = REPORTS / f'{day}.md'
    path.write_text(report(rows, day), encoding='utf-8')
    rate = sum(row['passed'] for row in rows) / len(rows)
    print(f'\n{rate:.0%} passed. Report: {path.relative_to(ROOT)}')
    return 0 if rate >= args.min_pass else 1


if __name__ == '__main__':
    sys.exit(asyncio.run(main()))
