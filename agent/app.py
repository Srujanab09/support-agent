"""HTTP API for the support agent.

Run locally from the repo root:
    uv run uvicorn app:app --app-dir agent --port 8000
"""
from fastapi import FastAPI
from pydantic import BaseModel, Field

from answer import answer, check_citations

app = FastAPI(title="Support Agent")


class Ask(BaseModel):
    question: str = Field(min_length=3, max_length=2000)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/ask")
def ask(req: Ask):
    text, hits = answer(req.question)
    return {
        "answer": text,
        "sources": [
            {"n": i, "source": h.payload["source"], "chunk": h.payload["chunk"], "score": round(h.score, 3)}
            for i, h in enumerate(hits, 1)
        ],
        "citation_check": check_citations(text, len(hits)),
    }