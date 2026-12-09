"""Answer a support question from the help docs, with numbered citations.

Run from the repo root:
    uv run python agent/answer.py "Server shows a fan failure error. What should I do?"
"""
import os
import re
import sys

import ollama
from qdrant_client import QdrantClient

from ingest import COLLECTION, QDRANT_URL, embed

CHAT_MODEL = os.getenv("CHAT_MODEL", "llama3.1:8b")  # override with an env var
TOP_K = 4
MIN_SCORE = 0.55  # tune after looking at real scores
NO_ANSWER = "I don't have enough information in the help docs to answer this."

SYSTEM = f"""You are a support assistant for server fleet tickets.
Answer ONLY from the numbered sources. Cite every claim like [1] or [2].
If the sources don't contain the answer, reply exactly: {NO_ANSWER}"""


def retrieve(client: QdrantClient, question: str):
    vec = embed([question], "search_query: ")[0]
    hits = client.query_points(COLLECTION, query=vec, limit=TOP_K).points
    return [h for h in hits if h.score >= MIN_SCORE]


def answer(question: str):
    client = QdrantClient(url=QDRANT_URL)
    hits = retrieve(client, question)
    if not hits:  # weak evidence: refuse before calling the model
        return NO_ANSWER, []
    context = "\n\n".join(
        f"[{i}] {h.payload['title']} ({h.payload['source']})\n{h.payload['text']}"
        for i, h in enumerate(hits, 1)
    )
    resp = ollama.chat(
        model=CHAT_MODEL,
        messages=[
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": f"Sources:\n{context}\n\nQuestion: {question}"},
        ],
        options={"temperature": 0},
    )
    return resp["message"]["content"], hits


def check_citations(text: str, n_sources: int) -> str:
    if text.strip() == NO_ANSWER:
        return "refused (no answer)"
    cited = {int(c) for c in re.findall(r"\[(\d+)\]", text)}
    if not cited:
        return "WARNING: no citations"
    bad = sorted(c for c in cited if c < 1 or c > n_sources)
    return f"WARNING: cites missing sources {bad}" if bad else f"ok, cites {sorted(cited)}"


if __name__ == "__main__":
    q = " ".join(sys.argv[1:]) or "How do I fix a fan failure alert?"
    text, hits = answer(q)
    print(text, "\n")
    for i, h in enumerate(hits, 1):
        print(f"[{i}] {h.payload['source']}#{h.payload['chunk']}  score={h.score:.3f}")
    print("\nCitation check:", check_citations(text, len(hits)))