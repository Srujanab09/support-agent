"""Day 11: the support agent as a LangGraph graph.
classify -> retrieve -> (call_tools) -> answer, or escalate."""
import asyncio
import json
import os
import re
import sys
from typing import TypedDict

from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_ollama import ChatOllama, OllamaEmbeddings
from langgraph.graph import END, START, StateGraph
from qdrant_client import QdrantClient

OLLAMA_URL = os.getenv('OLLAMA_BASE_URL', 'http://localhost:11434')
QDRANT_URL = os.getenv('QDRANT_URL', 'http://localhost:6333')
MCP_URL = os.getenv('MCP_URL', 'http://localhost:8080/mcp')
MAX_TOOL_CALLS = int(os.getenv('MAX_TOOL_CALLS', '5'))
MIN_SCORE = float(os.getenv('MIN_SCORE', '0.55'))
DEVICE_ID = re.compile(r'srv-[a-z]-\d{3}')

llm = ChatOllama(model='llama3.1:8b', base_url=OLLAMA_URL, temperature=0)
classifier = ChatOllama(model='llama3.1:8b', base_url=OLLAMA_URL, temperature=0, format='json')
embedder = OllamaEmbeddings(model='nomic-embed-text', base_url=OLLAMA_URL)
qdrant = QdrantClient(url=QDRANT_URL)
mcp = MultiServerMCPClient({'fleet': {'url': MCP_URL, 'transport': 'streamable_http'}})


class TicketState(TypedDict, total=False):
    ticket: str
    category: str
    device_id: str | None
    docs: list[dict]
    tool_results: list[str]
    tool_calls: int
    budget_hit: bool
    answer: str
    escalated: bool
    reason: str


async def classify(state: TicketState) -> dict:
    match = DEVICE_ID.search(state['ticket'].lower())
    prompt = ('Classify this support ticket as one word: device, how_to, account or unclear. '
              'Reply with JSON like {"category": "device"}.\n\nTicket: ' + state['ticket'])
    reply = await classifier.ainvoke(prompt)
    try:
        category = json.loads(reply.content).get('category', 'unclear')
    except json.JSONDecodeError:
        category = 'unclear'
    return {'category': category, 'device_id': match.group(0) if match else None,
            'tool_calls': 0, 'tool_results': [], 'budget_hit': False}


async def retrieve(state: TicketState) -> dict:
    vector = await embedder.aembed_query(state['ticket'])
    hits = qdrant.query_points('help_docs', query=vector, limit=4).points
    return {'docs': [{'score': hit.score, **(hit.payload or {})} for hit in hits]}


async def call_tools(state: TicketState) -> dict:
    tools = {tool.name: tool for tool in await mcp.get_tools()}
    calls = state.get('tool_calls', 0)
    results = list(state.get('tool_results', []))
    plan = []
    if state.get('device_id'):
        plan.append(('get_device', {'deviceId': state['device_id']}))
    plan.append(('search_tickets', {'query': state['ticket']}))
    budget_hit = False
    for name, args in plan:
        if calls >= MAX_TOOL_CALLS:
            budget_hit = True
            break
        calls += 1
        try:
            results.append(f'{name}: {await tools[name].ainvoke(args)}')
        except Exception as err:  # a failed tool is evidence for the model, not a crash
            results.append(f'{name} failed: {err}')
    return {'tool_calls': calls, 'tool_results': results, 'budget_hit': budget_hit}


async def answer(state: TicketState) -> dict:
    docs = '\n\n'.join(str(doc) for doc in state.get('docs', []))
    tools = '\n'.join(state.get('tool_results', []))
    prompt = ('You are a support agent. Answer the ticket using only the help docs and tool results below. '
              'Cite the source of each help doc you use in square brackets. If they do not answer it, reply exactly: ESCALATE\n\n'
              f'Help docs:\n{docs}\n\nTool results:\n{tools}\n\nTicket: {state["ticket"]}')
    reply = (await llm.ainvoke(prompt)).content.strip()
    if reply == 'ESCALATE':
        return {'escalated': True, 'reason': 'the docs and tools did not answer it'}
    return {'answer': reply, 'escalated': False}


def escalate(state: TicketState) -> dict:
    if state.get('reason'):
        reason = state['reason']
    elif state.get('budget_hit'):
        reason = f'the tool budget of {MAX_TOOL_CALLS} calls ran out'
    elif state.get('category') == 'unclear':
        reason = 'the ticket is too vague to act on'
    else:
        reason = 'no help doc matched closely enough'
    return {'escalated': True, 'reason': reason, 'answer': f'Handing this ticket to a person: {reason}.'}


def route_after_retrieve(state: TicketState) -> str:
    best = max((doc['score'] for doc in state.get('docs', [])), default=0.0)
    if state.get('category') == 'unclear' and not state.get('device_id'):
        return 'escalate'
    if state.get('device_id') or state.get('category') == 'device':
        return 'call_tools'
    if best < MIN_SCORE:
        return 'escalate'
    return 'answer'


def route_after_tools(state: TicketState) -> str:
    return 'escalate' if state.get('budget_hit') else 'answer'


def route_after_answer(state: TicketState) -> str:
    return 'escalate' if state.get('escalated') else END


builder = StateGraph(TicketState)
builder.add_node('classify', classify)
builder.add_node('retrieve', retrieve)
builder.add_node('call_tools', call_tools)
builder.add_node('answer', answer)
builder.add_node('escalate', escalate)
builder.add_edge(START, 'classify')
builder.add_edge('classify', 'retrieve')
builder.add_conditional_edges('retrieve', route_after_retrieve, ['call_tools', 'answer', 'escalate'])
builder.add_conditional_edges('call_tools', route_after_tools, ['answer', 'escalate'])
builder.add_conditional_edges('answer', route_after_answer, ['escalate', END])
builder.add_edge('escalate', END)
graph = builder.compile()


async def main(ticket: str) -> None:
    result = await graph.ainvoke({'ticket': ticket})
    for key in ('category', 'device_id', 'tool_calls', 'escalated', 'reason', 'answer'):
        print(f'{key}: {result.get(key)}')


if __name__ == '__main__':
    asyncio.run(main(' '.join(sys.argv[1:]) or 'Server srv-b-014 keeps rebooting'))