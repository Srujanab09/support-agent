"""The support agent as a LangGraph graph, with memory and human review.
classify -> retrieve -> (call_tools) -> answer -> (review) -> finish, or escalate -> finish.

Chat with it from the repo root (you play the customer and the reviewer):
    uv run python agent/graph.py demo1
"""
import asyncio
import json
import operator
import os
import re
import sys
import uuid
from typing import Annotated, TypedDict

from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_ollama import ChatOllama, OllamaEmbeddings
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from qdrant_client import QdrantClient

OLLAMA_URL = os.getenv('OLLAMA_HOST') or os.getenv('OLLAMA_BASE_URL', 'http://localhost:11434')
CHAT_MODEL = os.getenv('CHAT_MODEL', 'llama3.1:8b')
QDRANT_URL = os.getenv('QDRANT_URL', 'http://localhost:6333')
MCP_URL = os.getenv('MCP_URL', 'http://localhost:8080/mcp')
MAX_TOOL_CALLS = int(os.getenv('MAX_TOOL_CALLS', '5'))
MIN_SCORE = float(os.getenv('MIN_SCORE', '0.55'))
REVIEW_CATEGORIES = set(os.getenv('REVIEW_CATEGORIES', 'device').split(','))
DEVICE_ID = re.compile(r'srv-[a-z]-\d{3}')

llm = ChatOllama(model=CHAT_MODEL, base_url=OLLAMA_URL, temperature=0)
classifier = ChatOllama(model=CHAT_MODEL, base_url=OLLAMA_URL, temperature=0, format='json')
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
    reason: str | None
    history: Annotated[list[str], operator.add]   # kept across turns: new lines are added, not replaced
    approved: bool | None                          # the reviewer's decision


async def classify(state: TicketState) -> dict:
    match = DEVICE_ID.search(state['ticket'].lower())
    prompt = ('Classify this support ticket as one word: device, how_to, account or unclear. '
              'Reply with JSON like {"category": "device"}.\n\nTicket: ' + state['ticket'])
    reply = await classifier.ainvoke(prompt)
    try:
        category = json.loads(reply.content).get('category', 'unclear')
    except json.JSONDecodeError:
        category = 'unclear'
    # The checkpointer keeps last turn's values, so clear everything this turn will set.
    return {'category': category,
            'device_id': match.group(0) if match else state.get('device_id'),   # remember the device
            'history': [f"customer: {state['ticket']}"],
            'tool_calls': 0, 'tool_results': [], 'budget_hit': False,
            'answer': '', 'escalated': False, 'reason': None, 'approved': None}


async def retrieve(state: TicketState) -> dict:
    vector = await embedder.aembed_query('search_query: ' + state['ticket'])  # same prefix rule as ingest.py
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


def doc_id(doc: dict) -> str:
    """The name the model cites: the help doc's file name without .md."""
    return (doc.get('source') or doc.get('id') or 'unknown').removesuffix('.md')


async def answer(state: TicketState) -> dict:
    earlier = '\n'.join(state.get('history', [])[-7:-1]) or '(none)'   # the last three exchanges
    docs = '\n\n'.join(f"[{doc_id(doc)}]\n{doc.get('text', '')}" for doc in state.get('docs', []))
    tools = '\n'.join(state.get('tool_results', []))
    prompt = ('You are a support agent. Answer the ticket using only the help docs and tool results below. '
              'Cite the help docs you used by the id in brackets, like [jobs-stuck-in-queue]. '
              'If they do not answer it, reply exactly: ESCALATE\n\n'
              f'Earlier in this conversation:\n{earlier}\n\n'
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


def review(state: TicketState) -> dict:
    """Pause until a person approves, edits or rejects the draft.

    On resume this node runs again from its first line, so no model or tool calls before interrupt().
    """
    decision = interrupt({'draft': state['answer'], 'category': state.get('category'),
                          'device_id': state.get('device_id'), 'tool_results': state.get('tool_results', [])})
    if decision.get('approved'):
        return {'approved': True, 'answer': decision.get('edited_answer') or state['answer']}
    return {'approved': False, 'reason': f"a reviewer rejected the draft: {decision.get('note') or 'no note'}"}


def finish(state: TicketState) -> dict:
    """Every path ends here, so the reply goes into the history."""
    return {'history': [f"agent: {state.get('answer', '')}"]}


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
    if state.get('escalated'):
        return 'escalate'
    if state.get('category') in REVIEW_CATEGORIES or state.get('tool_calls', 0) > 0:
        return 'review'
    return 'finish'


def route_after_review(state: TicketState) -> str:
    return 'finish' if state.get('approved') else 'escalate'


builder = StateGraph(TicketState)
builder.add_node('classify', classify)
builder.add_node('retrieve', retrieve)
builder.add_node('call_tools', call_tools)
builder.add_node('answer', answer)
builder.add_node('review', review)
builder.add_node('escalate', escalate)
builder.add_node('finish', finish)
builder.add_edge(START, 'classify')
builder.add_edge('classify', 'retrieve')
builder.add_conditional_edges('retrieve', route_after_retrieve, ['call_tools', 'answer', 'escalate'])
builder.add_conditional_edges('call_tools', route_after_tools, ['answer', 'escalate'])
builder.add_conditional_edges('answer', route_after_answer, ['review', 'finish', 'escalate'])
builder.add_conditional_edges('review', route_after_review, ['finish', 'escalate'])
builder.add_edge('escalate', 'finish')
builder.add_edge('finish', END)
# InMemorySaver forgets everything when the process stops: fine for one local worker.
graph = builder.compile(checkpointer=InMemorySaver())


async def chat(thread_id: str) -> None:
    config = {'configurable': {'thread_id': thread_id}}
    print(f'thread {thread_id}. Empty line to quit.')
    while ticket := input('\ncustomer> ').strip():
        result = await graph.ainvoke({'ticket': ticket}, config)
        while '__interrupt__' in result:          # the graph paused in review()
            print('\nDRAFT FOR REVIEW:\n' + result['__interrupt__'][0].value['draft'])
            choice = input('approve (y), edit (e) or reject (n)? ').strip().lower()
            if choice == 'y':
                decision = {'approved': True}
            elif choice == 'e':
                decision = {'approved': True, 'edited_answer': input('your version: ')}
            else:
                decision = {'approved': False, 'note': input('why? ')}
            result = await graph.ainvoke(Command(resume=decision), config)
        for key in ('category', 'device_id', 'tool_calls', 'escalated', 'approved', 'reason', 'answer'):
            print(f'{key}: {result.get(key)}')


if __name__ == '__main__':
    asyncio.run(chat(sys.argv[1] if len(sys.argv) > 1 else str(uuid.uuid4())[:8]))
