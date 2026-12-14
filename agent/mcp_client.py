"""Talk to the MCP tool server (the Spring Boot fleet server) from Python.

Run from the repo root, with the stack up:
    uv run python agent/mcp_client.py                      # list the tools
    uv run python agent/mcp_client.py get_device '{"deviceId": "srv-b-014"}'
"""
import asyncio
import json
import os
import sys

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

MCP_URL = os.getenv("MCP_URL", "http://localhost:8080/mcp")  # Docker sets http://mcp:8080/mcp


async def _list_tools() -> list:
    async with streamable_http_client(MCP_URL) as (read, write, *_):
        async with ClientSession(read, write) as session:
            await session.initialize()
            return (await session.list_tools()).tools


async def _call_tool(name: str, args: dict) -> dict:
    async with streamable_http_client(MCP_URL) as (read, write, *_):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool(name, args)
            text = "\n".join(c.text for c in result.content if getattr(c, "type", "") == "text")
            return {"ok": not result.is_error, "text": text}


def list_tools_for_llm() -> list[dict]:
    """The server's tools in the format Ollama's chat(tools=...) expects."""
    return [
        {"type": "function",
         "function": {"name": t.name, "description": t.description or "", "parameters": t.input_schema}}
        for t in asyncio.run(_list_tools())
    ]


def call_tool(name: str, args: dict) -> dict:
    """Call one tool. Never raises for a tool error: returns {"ok": False, "text": reason}."""
    try:
        return asyncio.run(_call_tool(name, args))
    except Exception as e:  # server down, timeout, bad response
        while isinstance(e, ExceptionGroup):  # asyncio wraps errors in groups: show the real one
            e = e.exceptions[0]
        return {"ok": False, "text": f"tool call failed: {e.__class__.__name__}: {e}"}


if __name__ == "__main__":
    if len(sys.argv) == 1:
        for tool in list_tools_for_llm():
            fn = tool["function"]
            print(f"{fn['name']}: {fn['description']}")
            print("   parameters:", json.dumps(fn["parameters"].get("properties", {})))
    else:
        print(json.dumps(call_tool(sys.argv[1], json.loads(sys.argv[2] if len(sys.argv) > 2 else "{}")), indent=2))
