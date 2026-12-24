"""Streaming endpoints: the Genie chat and live order tracking.

SSE (server-sent events) = the server keeps one reply open and sends small pieces as they happen.
"""
import asyncio
import json
import logging
import time
from collections import defaultdict, deque
from typing import Annotated

from anyio import to_thread
from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from . import agent, orders
from .api import Db, Me, TokenOut, bearer
from .config import PUBLIC_URL
from .db import SessionLocal
from .errors import RuleError
from .models import Chat, User
from .security import issue_token

log = logging.getLogger("twiggy.chat")
router = APIRouter(prefix="/api")
_busy: set[int] = set()
_recent: dict[int, deque] = defaultdict(deque)
MESSAGES_PER_MINUTE = 15
HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=600)


class ChatOut(BaseModel):
    messages: list[dict]
    preview: dict | None = None
    wall: dict | None = None


class ConnectOut(TokenOut):
    url: str


def _sse(event: dict) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


@router.get("/chat")
def read_chat(s: Db, user: Me) -> ChatOut:
    chat = s.get(Chat, user.id)
    return ChatOut(messages=chat.messages, preview=chat.state.get("preview"),
                   wall=chat.state.get("wall")) if chat else ChatOut(messages=[])


@router.delete("/chat", status_code=204)
def new_chat(s: Db, user: Me) -> None:
    chat = s.get(Chat, user.id)
    if chat:
        s.delete(chat)


@router.post("/chat")
async def chat(data: ChatIn, user: Me, token: Annotated[str, Depends(bearer)]) -> StreamingResponse:
    user_id = user.id
    recent = _recent[user_id]
    while recent and recent[0] < time.monotonic() - 60:
        recent.popleft()
    if len(recent) >= MESSAGES_PER_MINUTE:
        raise RuleError("SLOW_DOWN", "Too many messages. Wait a minute and try again.", 429)
    if user_id in _busy:
        raise RuleError("BUSY", "Genie is still answering your last message.", 409)
    recent.append(time.monotonic())

    async def events():
        _busy.add(user_id)
        try:
            async for event in agent.run_turn(user_id, token, data.message.strip()):
                yield _sse(event)
        except Exception:
            log.exception("chat turn failed")
            yield _sse({"type": "error", "message": "Something went wrong. Check your cart, then try again."})
        finally:
            _busy.discard(user_id)

    return StreamingResponse(events(), media_type="text/event-stream", headers=HEADERS)


@router.get("/orders/{order_id}/events")
async def order_events(order_id: str, user: Me) -> StreamingResponse:
    """Pushes the order to the screen each time its status changes."""
    user_id = user.id

    def read():
        with SessionLocal() as s:
            return orders.order_out(orders.get_order(s, s.get(User, user_id), order_id)).model_dump()

    first = await to_thread.run_sync(read)  # a wrong id gives a normal 404 here

    async def events():
        order, last = first, None
        while True:
            if order["status"] != last:
                last = order["status"]
                yield _sse({"type": "order", "order": order})
            if last in ("DELIVERED", "CANCELLED"):
                return
            await asyncio.sleep(2)
            order = await to_thread.run_sync(read)

    return StreamingResponse(events(), media_type="text/event-stream", headers=HEADERS)


@router.post("/connect")
def connect(s: Db, user: Me) -> ConnectOut:
    """A separate token, so the user can order from Claude, Cursor or another MCP app."""
    return ConnectOut(token=issue_token(s, user), url=f"{PUBLIC_URL}/mcp")
