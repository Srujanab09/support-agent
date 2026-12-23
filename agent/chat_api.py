"""Conversations with the agent, and the review step a person does before some answers go out."""
import uuid

from fastapi import APIRouter, HTTPException
from langgraph.types import Command
from pydantic import BaseModel, Field

from graph import graph

router = APIRouter()


class ChatIn(BaseModel):
    message: str = Field(min_length=3, max_length=2000)
    thread_id: str | None = Field(default=None, min_length=1, max_length=64)   # leave out to start a new one


class ReviewIn(BaseModel):
    approved: bool
    edited_answer: str | None = Field(default=None, max_length=4000)
    note: str | None = Field(default=None, max_length=500)


def to_reply(thread_id: str, result: dict) -> dict:
    if '__interrupt__' in result:
        return {'thread_id': thread_id, 'status': 'pending_review',
                'draft': result['__interrupt__'][0].value['draft']}
    return {'thread_id': thread_id, 'status': 'escalated' if result.get('escalated') else 'answered',
            'answer': result.get('answer'), 'reason': result.get('reason')}


@router.post('/chat')
async def chat(body: ChatIn) -> dict:
    thread_id = body.thread_id or uuid.uuid4().hex[:12]
    config = {'configurable': {'thread_id': thread_id}}
    if 'review' in graph.get_state(config).next:   # a run that crashed elsewhere may start over
        raise HTTPException(409, 'This conversation has a draft waiting for review.')
    return to_reply(thread_id, await graph.ainvoke({'ticket': body.message}, config))


@router.post('/chat/{thread_id}/review')
async def review(thread_id: str, body: ReviewIn) -> dict:
    config = {'configurable': {'thread_id': thread_id}}
    if 'review' not in graph.get_state(config).next:
        raise HTTPException(404, 'No draft is waiting for review in this conversation.')
    return to_reply(thread_id, await graph.ainvoke(Command(resume=body.model_dump()), config))
