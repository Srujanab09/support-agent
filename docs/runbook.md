# Runbook: starting the stack and recovery tests

Start: `docker compose -f infra/docker-compose.yml up -d --build --wait`
Shortcut used below: `alias dc='docker compose -f infra/docker-compose.yml'`

## Recovery tests (run Dec 14, 2026)

| # | Test | What I did | Result |
| --- | --- | --- | --- |
| 1 | All healthy | `dc up -d --build --wait` | all 4 healthy; agent waited for Qdrant and the MCP server |
| 4 | MCP server up | `curl localhost:8080/actuator/health` | `{"status":"UP"}` |
| 5 | Agent crash | `docker exec support-agent sh -c 'kill 1'` | restarted by Docker, back to healthy |
| 6 | MCP crash | `docker exec fleet-mcp sh -c 'kill 1'` | restarted, back to healthy |
| 7 | Qdrant down | `docker stop support-qdrant` | `/ready` 503, agent unhealthy, `/health` still 200; after `docker start` the agent turned healthy by itself |
| 8 | Full restart | `dc down` then `dc up -d --wait` | index still 10 points, no re-indexing |
| 9 | Docker restart | quit and reopen Docker Desktop | all 4 came back healthy without `up` |

## What I learned

- `docker kill` and `docker stop` count as a manual stop, so `restart: unless-stopped` does NOT restart the container. A real crash (the process exits by itself) does. To simulate a crash, kill PID 1 from inside the container.
- Docker does not restart an unhealthy container; health status is information. On ECS or Kubernetes a failing check replaces or restarts it.
- Liveness (`/health`) and readiness (`/ready`) answer different questions: during the Qdrant outage the agent was alive but not ready.
- Named volumes survive `down`; only `down -v` deletes data.

## Common fixes

- "failed to connect to the docker API": Docker Desktop isn't running (`open -a Docker`).
- Agent unhealthy, `/ready` says the collection is empty: `uv run python agent/ingest.py`.
- `/ready` says a model isn't pulled: `ollama pull llama3.1:8b` or `ollama pull nomic-embed-text`.
- `/ask` answers 503 "no keys set up": set `AGENT_API_KEYS` in `infra/.env`, then `dc up -d agent`.
- `/ask` answers 401: send the key in the `X-API-Key` header. To replace a key, add the new one after a comma, move clients over, then remove the old one.
