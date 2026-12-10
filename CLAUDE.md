# Support ticket agent

A support ticket agent built for learning and a portfolio.

## Stack
- agent/: Python, FastAPI and LangGraph
- mcp-server/: Java 21, Spring Boot and Spring AI MCP server
- data/: synthetic tickets and help docs
- evals/: test sets and scoring
- infra/: Docker Compose for Qdrant, the agent (and Postgres, not used yet)
- Everything runs locally: models in Ollama, services in Docker Compose (no AWS deployment)

## Rules
- Use only synthetic data. No real customer data or former employer code.
- Never commit secrets. Keep keys in .env, which Git ignores.
- Write tests for new code and keep changes small.

## Content rules
- Generic server fleet domain only. Never name a vendor, product, controller or vendor error code.
- Use invented data only: fake device IDs, and IP addresses from 192.0.2.0/24.
- Write every doc and ticket in original words. Never paste text from vendor docs or forums.
