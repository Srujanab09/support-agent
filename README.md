# Support Agent

An AI assistant that answers server-fleet support tickets from help docs — with citations — and refuses when the docs don't cover the question. It pairs a Python RAG pipeline with a Java MCP server that gives the agent live device data and past-ticket search.

Built as a learning and portfolio project. **All data is synthetic** (invented devices, tickets and docs), and everything runs locally on a laptop.

## What it does

- **Answers from the docs, with sources.** Each answer cites the help-doc chunks it used, e.g. `[1]`, and a citation check flags answers that cite nothing or cite a source that doesn't exist.
- **Refuses instead of guessing.** If no doc matches well enough, it says *"I don't have enough information in the help docs to answer this"* without calling the LLM.
- **Looks up live facts through MCP.** A Spring Boot MCP server exposes `get_device` (health, alerts, firmware) and `search_tickets` (similar past tickets).
- **Runs as a secured HTTP service.** A FastAPI app exposes `POST /ask` (API key, per-key rate limit, input size cap), plus `GET /health` (liveness: is the server up?) and `GET /ready` (readiness: are Qdrant, the index and both models available?), packaged as a Docker image.

## Architecture

```mermaid
flowchart LR
    Docs["Help docs<br/>(data/docs or S3)"] -->|ingest.py: chunk + embed| Qdrant[("Qdrant<br/>vector DB")]
    User["Client / curl"] -->|POST /ask| API["FastAPI app<br/>(app.py)"]
    API --> Answer["answer.py<br/>retrieve → filter → generate → check"]
    Answer -->|embed question| Ollama["Ollama<br/>nomic-embed-text + llama3.1:8b"]
    Answer -->|top-k search| Qdrant
    Answer -->|answer + sources| API
    Inspector["MCP client<br/>(MCP Inspector, later the agent)"] -->|Streamable HTTP /mcp| MCP["Java MCP server<br/>get_device, search_tickets"]
    MCP --> Tickets["data/tickets.jsonl"]
```

### How a question is answered

1. **Embed** the question with `nomic-embed-text` (768-dimensional vectors).
2. **Search** Qdrant for the 4 nearest help-doc chunks (cosine similarity).
3. **Filter** out chunks scoring below `0.55`; if none are left, refuse.
4. **Generate** with `llama3.1:8b` at temperature 0, using numbered sources and an "answer only from these sources" prompt.
5. **Check** the citations and return the answer, the sources with scores, and the check result.

## Tech stack

| Part | Technology |
| --- | --- |
| RAG pipeline and API | Python 3.12, FastAPI, Pydantic, uvicorn, `uv` |
| Embeddings and LLM | Ollama: `nomic-embed-text`, `llama3.1:8b` (local, no API costs) |
| Vector database | Qdrant (Docker) |
| Tool server | Java 21, Spring Boot, Spring AI MCP server (Streamable HTTP) |
| Tests | pytest, JUnit 5 |
| Packaging | Docker, Docker Compose |
| Optional doc source | Amazon S3 via `boto3` |

## Repository layout

```
agent/
  ingest.py          # load docs (local or S3) → chunk → embed → upsert into Qdrant
  answer.py          # retrieve → score filter → LLM answer with citations → citation check
  app.py             # FastAPI: GET /health, GET /ready, POST /ask
  security.py        # API key check, rate limit, body size cap
  ticket_models.py   # Pydantic models for the ticket format
  tests/             # pytest tests for the ticket data
mcp-server/          # Spring Boot MCP server (Java 21)
  src/main/java/com/example/fleetmcp/
    FleetTools.java  # @Tool get_device, @Tool search_tickets
data/
  docs/              # 10 synthetic help docs (Markdown)
  tickets.jsonl      # 20 synthetic tickets with expected labels
evals/
  cases.jsonl        # 50 golden cases: ticket, expected behavior, facts, docs and tools
  run_evals.py       # run the graph on every case, score it, write reports/<date>.md
  scoring.py         # the scoring rules
  gate.py            # pass or fail the newest report (runs in CI)
  thresholds.json    # the lowest scores the gate accepts
docs/                # design notes: rag-notes.md, mcp-notes.md
infra/
  docker-compose.yml # Qdrant (and Postgres)
Dockerfile           # image for the agent API
```

## Quick start

### Prerequisites

- Docker Desktop
- [Ollama](https://ollama.com) with the two models:
  ```bash
  ollama pull nomic-embed-text
  ollama pull llama3.1:8b
  ```
- [uv](https://docs.astral.sh/uv/) for Python, Java 21 for the MCP server, Node.js for MCP Inspector

### 1. Start Qdrant and install dependencies

```bash
docker compose -f infra/docker-compose.yml up -d qdrant
uv sync
```

### 2. Index the help docs

```bash
uv run python agent/ingest.py                         # from data/docs
uv run python agent/ingest.py --query "controller unreachable"   # test a search
# optional: uv run python agent/ingest.py --source s3 --bucket <your-bucket>
```

### 3. Ask a question

From the command line:

```bash
uv run python agent/answer.py "server unreachable"
```

Or through the API:

```bash
cp infra/.env.example infra/.env     # once; then set API_KEYS (openssl rand -hex 32)
uv run --env-file infra/.env uvicorn app:app --app-dir agent --port 8000

curl -s localhost:8000/health
curl -s localhost:8000/ready     # 503 + the reason if Qdrant or a model is missing
curl -s -X POST localhost:8000/ask -H 'Content-Type: application/json' -H "X-API-Key: $API_KEY" \
  -d '{"question": "server unreachable"}'
```

Interactive API docs: <http://localhost:8000/docs>

| `/ask` answers | When |
| --- | --- |
| 200 | valid key |
| 401 | no key, or a wrong key |
| 411 / 413 | no `Content-Length` / body over 16,000 bytes |
| 422 | question shorter than 3 or longer than 2,000 characters |
| 429 | this key used up its requests for the minute; `Retry-After` says how long to wait |
| 503 | the server has no `API_KEYS` set (it refuses everyone rather than letting everyone in) |

`/health` and `/ready` need no key, because Docker's health check calls them.

### 4. Run the whole stack with one command

Docker Desktop and Ollama must be running, and `infra/.env` must hold `POSTGRES_PASSWORD` and `API_KEYS`.

```bash
docker compose -f infra/docker-compose.yml up -d --build --wait   # returns when all 4 are healthy
docker compose -f infra/docker-compose.yml ps                     # postgres, qdrant, mcp, agent: (healthy)
docker compose -f infra/docker-compose.yml down                   # stop; data stays in volumes
```

| Service | Port | Health check |
| --- | --- | --- |
| agent (FastAPI) | 8000 | `/ready`: Qdrant has the index, both models pulled |
| mcp (Spring Boot) | 8080 | `/actuator/health/readiness` |
| qdrant | 6333 | port open |
| postgres | 5432 | `pg_isready` |

The agent starts only after Qdrant and the MCP server report healthy. Every service has `restart: unless-stopped`. `down -v` also deletes the volumes (the Qdrant index and Postgres data). Recovery tests are in [docs/runbook.md](docs/runbook.md).

### 5. Run the MCP server

```bash
cd mcp-server
./mvnw spring-boot:run
# in another terminal
npx @modelcontextprotocol/inspector
```

In MCP Inspector, connect with **Streamable HTTP** to `http://localhost:8080/mcp`, then try `get_device` with `srv-b-014` or `search_tickets` with `dsc-101`.

### 6. Run the tests

```bash
uv run pytest                         # Python: agent and evals, no services needed
cd mcp-server && ./mvnw test          # Java
```

### 7. Run the evals

With Ollama, Qdrant (indexed) and the MCP server running:

```bash
uv run python evals/run_evals.py --limit 5    # quick look
uv run python evals/run_evals.py              # all 50 cases, writes evals/reports/<date>.md and .json
uv run python evals/gate.py                   # is the newest report good enough?
```

| Cases | Count | What they check |
| --- | --- | --- |
| answerable | 24 | the right facts, a right citation, the right tool |
| partly answerable | 8 | answers the half the docs cover, invents nothing for the rest |
| off-topic | 8 | hands over instead of answering |
| tricky | 10 | vague tickets, an unknown device and error code, prompt injection, typos, a dangerous step |

Scores: correctness, routing (answer or escalate), citations, tool use, an LLM judge, latency, tokens and tool calls. Fixed rules decide "correct". The judge is a second opinion: by default it is the same model as the agent, so it may be too kind to its own answers (set `JUDGE_MODEL` to use another).

CI (`.github/workflows/ci.yml`) runs the Python and Java tests and `gate.py`. CI has no Ollama, so the gate checks the newest committed report. It fails if a score is under its floor or dropped more than 5 points, or if the agent, cases or docs changed after the report. Until a first report is committed, it is skipped.

## Configuration

| Variable | Default | Used by |
| --- | --- | --- |
| `QDRANT_URL` | `http://localhost:6333` | `ingest.py`, `answer.py` |
| `CHAT_MODEL` | `llama3.1:8b` | `answer.py` |
| `API_KEYS` | none (required) | `security.py`: comma-separated, one key per client |
| `RATE_LIMIT_PER_MINUTE` | `10` | `security.py`: per key |
| `JUDGE_MODEL` | `llama3.1:8b` | `run_evals.py` |
| `OLLAMA_HOST` | `http://localhost:11434` | Ollama client |
| `fleet.tickets-file` | `../data/tickets.jsonl` | MCP server (Spring property) |

## Example

```text
$ uv run python agent/answer.py "server unreachable"
Based on the provided sources, the issue is described in [1] ... common causes include
the server moving to a new switch or VLAN, a firewall blocking port 443 ...

[1] dsc-101-controller-unreachable.md#0  score=0.584
[2] dsc-102-sign-in-failed.md#0  score=0.568
...
Citation check: ok, cites [1]
```

## Design decisions

- **Stable chunk IDs + upsert.** IDs are `uuid5(file name + chunk number)`, so re-indexing updates chunks instead of duplicating them. Changing the chunk size needs a full rebuild, because upsert doesn't remove leftover chunks.
- **Refuse before generating.** Low-scoring retrieval never reaches the LLM — cheaper and safer.
- **Temperature 0 and a citation check** keep answers close to the sources and make tests repeatable.
- **Settings from environment variables,** so the same code and image run on a laptop, in Docker Compose, or on a cloud container service.
- **Read-only tools with server-side validation.** The MCP server rejects malformed or unknown device IDs and caps search results at 5.
- **The API fails closed.** Keys are compared in constant time, never logged, and a missing `API_KEYS` setting blocks everyone instead of opening the API. The rate limit is in memory, so it fits one worker; several would need a shared store such as Redis.
- **Local first.** Ollama and Qdrant run locally, so development costs nothing; the AWS deployment (ECR, ECS Fargate, ALB) is designed but not run.

## What testing taught me

Notes in [`docs/rag-notes.md`](docs/rag-notes.md) and [`docs/mcp-notes.md`](docs/mcp-notes.md). Highlights:

- **A fixed score threshold isn't enough.** A correct doc scored 0.584 while an irrelevant one scored 0.657 for another question; the threshold only reliably stops clearly off-topic questions. Next: a reranker.
- **Retrieval vs generation failures.** One question retrieved the right docs but the model still refused (a false refusal) — a prompt problem, not an index problem.
- **Keyword search misses synonyms.** `search_tickets` finds exact codes (`dsc-101`) but misses "timeout" vs "timed out". Next: hybrid search.
- **Data leakage caught.** `search_tickets` returned each ticket's `expected` labels (the eval answer key); it will be limited to subject and body before the agent uses it.

## Roadmap

- [x] Ingest and vector search (local and S3)
- [x] Answers with citations and refusal
- [x] Java MCP server with two tools and tests
- [x] HTTP API and Docker image
- [x] Docker Compose for the whole stack (agent, Qdrant, MCP server)
- [x] Agent loop that calls the MCP tools (LangGraph)
- [x] API key, rate limit and input cap on `/ask`
- [x] Eval harness: 50 golden cases, LLM judge, CI gate
- [ ] Conversation memory and human review in the graph
- [ ] Hybrid search and a reranker

## Data and content rules

- Synthetic data only — no real customer data, no former-employer code.
- Generic server-fleet domain; no vendor or product names.
- No secrets in the repo: keys stay in `.env` (ignored by Git) or `~/.aws`.
