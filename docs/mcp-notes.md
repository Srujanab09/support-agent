# MCP server notes

Spring Boot + Spring AI MCP server in `mcp-server/`.
Transport: Streamable HTTP at `http://localhost:8080/mcp`.
Run: `cd mcp-server && ./mvnw spring-boot:run` · Test: `./mvnw test` · Inspect: `npx @modelcontextprotocol/inspector`

## Tools

| Tool | Input | Returns | Bad input → error |
|------|-------|---------|-------------------|
| `get_device` | `deviceId`, e.g. `srv-b-014` (case-insensitive) | health, active alerts, firmware, model | wrong format → "deviceId must look like srv-b-014"; unknown ID → "Unknown device: <id>" |
| `search_tickets` | `query`, 1–200 characters of keywords | up to 5 tickets from `data/tickets.jsonl`, one JSON line each | empty or too long → "query must be 1 to 200 characters"; missing file → "Cannot read tickets file ..." |

Both tools are read-only: they can look but can't change anything.
Data is synthetic (fake device IDs, invented tickets).

## Inspector results (Dec 7–8)

`get_device`
- `srv-b-014` → UNKNOWN, alert "Controller unreachable on port 443"
- `server two` → error, rejected by the format check

`search_tickets` (every keyword must appear in the ticket line)

| Query | Result | Why |
|-------|--------|-----|
| `dsc-101` | T-001, T-017 | both have error code DSC-101 |
| `srv-b-014` | T-001 | only ticket with that device |
| `management` | T-002 | "out-of-band management passwords" |
| `timeout` | none | tickets say "timed out" |
| `controller` | none | tickets say "unreachable" |
| `controller unreachable` | none | no ticket has both words |

## Observations
- Keyword search misses synonyms ("timeout" vs "timed out", "controller unreachable" vs "can't reach"). The help docs use vector search for this reason; hybrid (keyword + vector) would fix it here.
- Results include each ticket's `expected` field (category, urgency, tools), which is the eval answer key. Before the agent uses this tool: search only `subject` + `body`, and drop `expected` from the output, so evals aren't contaminated (data leakage).
- Matching is case-insensitive substring, so `srv-b-01` would also match srv-b-014 and srv-b-015.

## Tests (`FleetToolsTest`, plain JUnit, no Spring context)
- known device returns status (uppercase ID accepted)
- bad device ID rejected
- unknown device rejected
- search finds the matching ticket (temp file via `@TempDir`)
- blank query rejected
