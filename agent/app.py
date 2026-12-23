"""HTTP API for the support agent.

Run locally from the repo root:
    uv run --env-file infra/.env uvicorn app:app --app-dir agent --port 8000

/health and /ready are open, so Docker can check them. /ask and /chat need an API key (see security.py).
"""
import ollama
from fastapi import Depends, FastAPI
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from qdrant_client import QdrantClient

from answer import CHAT_MODEL, answer, check_citations
from chat_api import router as chat_router
from ingest import COLLECTION, EMBED_MODEL, QDRANT_URL
from security import BodySizeLimit, require_api_key

app = FastAPI(title="Support Agent")
app.add_middleware(BodySizeLimit)
app.include_router(chat_router, dependencies=[Depends(require_api_key)])


class Ask(BaseModel):
    question: str = Field(min_length=3, max_length=2000)


@app.get("/health")
def health():
    """Liveness: is the web server running? Docker restarts the container if this fails."""
    return {"status": "ok"}


def _pulled_models() -> set[str]:
    """Names of the models Ollama has pulled, with and without their tag."""
    resp = ollama.list()
    models = resp.get("models", []) if isinstance(resp, dict) else resp.models
    names = set()
    for m in models:
        name = (m.get("model") or m.get("name")) if isinstance(m, dict) else (getattr(m, "model", None) or getattr(m, "name", None))
        if name:
            names.add(name)
            names.add(name.split(":")[0])  # "nomic-embed-text:latest" also counts as "nomic-embed-text"
    return names


@app.get("/ready")
def ready():
    """Readiness: can the agent answer right now? Checks Qdrant, the index and both models.

    Returns 200 when everything is ok, 503 otherwise. A load balancer would stop sending
    traffic on 503 but would not restart the container.
    """
    checks = {}
    try:
        info = QdrantClient(url=QDRANT_URL, timeout=3).get_collection(COLLECTION)
        checks["qdrant"] = "ok" if (info.points_count or 0) > 0 else f"collection '{COLLECTION}' is empty: run ingest.py"
    except Exception as e:
        checks["qdrant"] = f"unreachable ({e.__class__.__name__})"
    try:
        pulled = _pulled_models()
        for model in (EMBED_MODEL, CHAT_MODEL):
            checks[f"model {model}"] = "ok" if model in pulled else f"not pulled: run 'ollama pull {model}'"
    except Exception as e:
        checks["ollama"] = f"unreachable ({e.__class__.__name__})"
    is_ready = all(v == "ok" for v in checks.values())
    return JSONResponse(status_code=200 if is_ready else 503,
                        content={"status": "ready" if is_ready else "not ready", "checks": checks})


@app.post("/ask", dependencies=[Depends(require_api_key)])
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