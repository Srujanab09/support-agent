# Support Agent

An AI assistant that answers server-fleet support tickets from help docs — with citations — and refuses when the docs don't cover the question. It pairs a Python RAG pipeline with a Java MCP server that gives the agent live device data and past-ticket search.

Built as a learning and portfolio project. **All data is synthetic** (invented devices, tickets and docs), and everything runs locally on a laptop.

## What it does

- **Answers from the docs, with sources.** Each answer cites the help-doc chunks it used, e.g. `[1]`, and a citation check flags answers that cite nothing or cite a source that doesn't exist.
- **Refuses instead of guessing.** If no doc matches well enough, it says *"I don't have enough information in the help docs to answer this"* without calling the LLM.
- **Looks up live facts through MCP.** A Spring Boot MCP server exposes `get_device` (health, alerts, firmware) and `search_tickets` (similar past tickets).
- **Decides, remembers and asks for approval.** A LangGraph agent (`agent/graph.py`) classifies a ticket, searches the docs, calls the MCP tools and hands vague tickets to a person. It remembers each conversation, and any answer that used device tools waits for a reviewer.
- **Runs as an HTTP service.** A FastAPI app exposes `POST /ask`, `POST /chat` and `POST /chat/{thread_id}/review` (all need an API key), plus `GET /health` (liveness: is the server up?) and `GET /ready` (readiness: are Qdrant, the index and both models available?), packaged as a Docker image.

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
  graph.py           # LangGraph agent: classify → retrieve → tools → answer → review, with memory
  app.py             # FastAPI: GET /health, GET /ready, POST /ask
  chat_api.py        # POST /chat and POST /chat/{thread_id}/review
  security.py        # API key check and per-key rate limit
  ticket_models.py   # Pydantic models for the ticket format
  tests/             # pytest tests; models, Qdrant and MCP are faked, so they run offline
mcp-server/          # Spring Boot MCP server (Java 21)
  src/main/java/com/example/fleetmcp/
    FleetTools.java  # @Tool get_device, @Tool search_tickets
data/
  docs/              # 10 synthetic help docs (Markdown)
  tickets.jsonl      # 20 synthetic tickets with expected labels (eval set)
evals/
  cases.jsonl        # 50 test tickets with expected results
  run_evals.py       # scores the agent and writes evals/reports/<date>.md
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
cp -n infra/.env.example infra/.env        # then set API_KEYS and POSTGRES_PASSWORD in it
uv run --env-file infra/.env uvicorn app:app --app-dir agent --port 8000

# in another terminal
curl -s localhost:8000/health
curl -s localhost:8000/ready     # 503 + the reason if Qdrant or a model is missing
curl -s -X POST localhost:8000/ask -H 'Content-Type: application/json' -H "X-API-Key: $KEY" \
  -d '{"question": "server unreachable"}'      # KEY is one of your API_KEYS
```

No key or a wrong key gets 401, more than 20 requests a minute gets 429, and input over 2,000 characters gets 422.

To talk to the LangGraph agent, start the MCP server too (`docker compose -f infra/docker-compose.yml up -d qdrant mcp`):

```bash
uv run python agent/graph.py demo1             # chat in the terminal; you are customer and reviewer

curl -s localhost:8000/chat -H 'Content-Type: application/json' -H "X-API-Key: $KEY" \
  -d '{"message": "srv-b-014 is unreachable"}'           # "status": "pending_review" and a thread_id
curl -s localhost:8000/chat/THREAD_ID/review -H 'Content-Type: application/json' -H "X-API-Key: $KEY" \
  -d '{"approved": true}'                                # or "edited_answer", or false with a "note"
```

Conversations live in memory, so they are lost on restart; run one uvicorn worker.

Interactive API docs: <http://localhost:8000/docs>

### 4. Run the whole stack with one command

Docker Desktop and Ollama must be running, and `infra/.env` must hold `POSTGRES_PASSWORD` and `API_KEYS` (see `infra/.env.example`).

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
uv run pytest agent/tests -v          # Python
cd mcp-server && ./mvnw test          # Java
```

### 7. Run the evals

Needs Ollama, Qdrant (with the docs indexed) and the MCP server.

```bash
uv run python evals/run_evals.py --limit 10       # quick look
uv run python evals/run_evals.py                  # all 50 cases → evals/reports/<date>.md
uv run python evals/run_evals.py --judge          # also have the local model grade each answer
uv run python evals/run_evals.py --min-pass 0.8   # exit code 1 below 80%, for a CI gate
```

Each case is checked for the right outcome (answer or escalate), required facts, citations, tool use and the tool budget. The report adds latency, tokens and cost.

## Configuration

| Variable | Default | Used by |
| --- | --- | --- |
| `QDRANT_URL` | `http://localhost:6333` | `ingest.py`, `answer.py` |
| `CHAT_MODEL` | `llama3.1:8b` | `answer.py`, `graph.py` |
| `MCP_URL` | `http://localhost:8080/mcp` | `graph.py`, `mcp_client.py` |
| `MAX_TOOL_CALLS` | `5` | `graph.py` |
| `REVIEW_CATEGORIES` | `device` | `graph.py`: ticket categories that always need review |
| `API_KEYS` | none: calls are refused with 503 | `security.py`, comma-separated |
| `RATE_LIMIT_PER_MINUTE` | `20` | `security.py`, per key |
| `OLLAMA_HOST` | `http://localhost:11434` | Ollama client, `graph.py` |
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
- [x] LangGraph agent: MCP tools, tool budget, memory and human review
- [x] API key and per-key rate limit
- [ ] Hybrid search and a reranker
- [x] Eval harness with 50 cases
- [ ] First eval report, then run it on every change

## Data and content rules

- Synthetic data only — no real customer data, no former-employer code.
- Generic server-fleet domain; no vendor or product names.
- No secrets in the repo: keys stay in `.env` (ignored by Git) or `~/.aws`.
