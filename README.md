# Support Agent

An AI assistant that answers server-fleet support tickets from help docs — with citations — and refuses when the docs don't cover the question. It pairs a Python RAG pipeline with a Java MCP server that gives the agent live device data and past-ticket search.

Built as a learning and portfolio project. **All data is synthetic** (invented devices, tickets and docs), and everything runs locally on a laptop.

## What it does

- **Answers from the docs, with sources.** Each answer cites the help-doc chunks it used, e.g. `[1]`, and a citation check flags answers that cite nothing or cite a source that doesn't exist.
- **Refuses instead of guessing.** If no doc matches well enough, it says *"I don't have enough information in the help docs to answer this"* without calling the LLM.
- **Looks up live facts through MCP.** A Spring Boot MCP server exposes `get_device` (health, alerts, firmware) and `search_tickets` (similar past tickets).
- **Runs as an HTTP service.** A FastAPI app exposes `POST /ask`, which needs an API key, plus `GET /health` (liveness: is the server up?) and `GET /ready` (readiness: are Qdrant, the index and both models available?), packaged as a Docker image.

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
  chat_api.py        # POST /chat, POST /chat/{thread_id}/review
  security.py        # API key, per-key rate limit, body size cap
  graph.py           # LangGraph agent: classify → retrieve → call tools → answer → review, or escalate
  ticket_models.py   # Pydantic models for the ticket format
  tests/             # pytest tests (no Ollama, Qdrant or MCP needed)
evals/
  cases.jsonl        # 50 questions with an answer key
  run_evals.py       # scores the agent and writes reports/<date>.md
mcp-server/          # Spring Boot MCP server (Java 21)
  src/main/java/com/example/fleetmcp/
    FleetTools.java  # @Tool get_device, @Tool search_tickets
data/
  docs/              # 10 synthetic help docs (Markdown)
  tickets.jsonl      # 20 synthetic tickets with expected labels (eval set)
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
cp -n infra/.env.example infra/.env   # then set AGENT_API_KEYS, for example from: openssl rand -hex 32
uv run --env-file infra/.env uvicorn app:app --app-dir agent --port 8000

curl -s localhost:8000/health
curl -s localhost:8000/ready     # 503 + the reason if Qdrant or a model is missing
curl -s -X POST localhost:8000/ask -H 'Content-Type: application/json' -H "X-API-Key: $KEY" \
  -d '{"question": "server unreachable"}'
```

Interactive API docs: <http://localhost:8000/docs> (use **Authorize** to enter the key)

| Response | When |
| --- | --- |
| 401 | the key is missing or wrong |
| 429 | more than `RATE_LIMIT_PER_MINUTE` requests in 60 seconds with one key; `Retry-After` says how long to wait |
| 413, 422 | the body is over 16 KB, or the question is over 2,000 characters |
| 503 | the server has no keys set up, so it stays closed |

#### Conversations and human review

`POST /chat` runs the LangGraph agent and remembers the conversation. Answers about a device, or that used a tool, wait for a person:

```bash
curl -s localhost:8000/chat -H 'Content-Type: application/json' -H "X-API-Key: $KEY" \
  -d '{"message": "srv-b-014 keeps rebooting"}'            # "status": "pending_review", a draft and a thread_id
curl -s localhost:8000/chat/THREAD_ID/review -H 'Content-Type: application/json' -H "X-API-Key: $KEY" \
  -d '{"approved": true}'                                  # or edited_answer, or approved: false with a note
```

Send `thread_id` with the next message to continue. A rejected draft escalates with the reviewer's note. Conversations live in memory, so a restart loses them and the API must run as one worker. Any valid key can review; there is no separate reviewer role yet.

### 4. Run the whole stack with one command

Docker Desktop and Ollama must be running, and `infra/.env` must hold `POSTGRES_PASSWORD` and `AGENT_API_KEYS`.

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

GitHub Actions runs both on every push and pull request.

### 7. Run the evals

With Ollama running, the docs indexed, and `qdrant` and `mcp` up:

```bash
uv run python evals/run_evals.py                   # 50 cases, writes evals/reports/<date>.md
uv run python evals/run_evals.py --judge           # also grade the answers with JUDGE_MODEL
uv run python evals/run_evals.py --ids E-001 E-035 # a quick check of a few cases
uv run python evals/run_evals.py --save-baseline   # keep these scores as the ones to beat
uv run python evals/run_evals.py --gate            # exit 1 if a score is over 5 points below the baseline
```

The evals run the LangGraph agent in `graph.py`. `POST /ask` still uses the simpler pipeline in `answer.py`, so these scores don't describe it. For answers that wait for review, the draft is scored.

The cases are 24 answerable, 10 partly answerable, 8 off-topic and 8 tricky. Correctness, citations, tool use and escalation are scored by plain code; the judge is an extra opinion and never decides the gate. The gate runs on the laptop before a push, because the CI runner has no model.

## Configuration

| Variable | Default | Used by |
| --- | --- | --- |
| `QDRANT_URL` | `http://localhost:6333` | `ingest.py`, `answer.py` |
| `CHAT_MODEL` | `llama3.1:8b` | `answer.py` |
| `OLLAMA_HOST` | `http://localhost:11434` | Ollama client |
| `AGENT_API_KEYS` | none (`/ask` answers 503) | `security.py`; one or more keys, separated by commas |
| `RATE_LIMIT_PER_MINUTE` | `10` | `security.py`, per key |
| `REVIEW_CATEGORIES` | `device` | `graph.py`; ticket categories a person must approve, separated by commas |
| `JUDGE_MODEL` | `llama3.1:8b` | `run_evals.py --judge` |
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
- **Closed by default.** With no key set up, `/ask` refuses everyone. Keys are compared in constant time and never logged. The rate limit lives in the process, so running more than one worker needs a shared store such as Redis.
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
- [x] Agent loop that calls the MCP tools (LangGraph)
- [x] Conversation memory and human review
- [x] API key, rate limit and input caps
- [ ] Hybrid search and a reranker
- [x] Eval harness: 50 cases, a judge model and a regression gate
- [ ] First eval report and baseline

## Data and content rules

- Synthetic data only — no real customer data, no former-employer code.
- Generic server-fleet domain; no vendor or product names.
- No secrets in the repo: keys stay in `.env` (ignored by Git) or `~/.aws`.
