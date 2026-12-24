"""Talks to the AI model and streams its reply. Works with Gemini and Groq."""
import json
import logging
import time
from typing import AsyncIterator

import httpx2

from .config import LLM_PROVIDERS

log = logging.getLogger("twiggy.llm")


SILENCE_LIMIT = 15   # seconds without a single word from a model before we try the next one
REST_SECONDS = 180   # a model that failed is tried last for this long
_failed_at: dict[str, float] = {}


class LLMError(Exception):
    pass


def _messages_for(provider: str, messages: list[dict]) -> list[dict]:
    """Gemini needs its 'extra_content' (thought signature) sent back. Others reject it."""
    if provider == "gemini":
        return messages
    return [{**m, "tool_calls": [{k: v for k, v in c.items() if k != "extra_content"} for c in m["tool_calls"]]}
            if m.get("tool_calls") else m for m in messages]


async def stream(messages: list[dict], tools: list[dict]) -> AsyncIterator[tuple[str, object]]:
    """Yields ("text", piece) while the AI writes, then ("done", {tool_calls, usage, model})."""
    providers = [p for p in LLM_PROVIDERS if p["key"]]
    if not providers:
        raise LLMError("No AI key is set. Add GEMINI_API_KEY or GROQ_API_KEY to the .env file and restart.")
    # Models that failed a moment ago go to the end of the line. The rest keep their order.
    now = time.monotonic()
    providers.sort(key=lambda p: now - _failed_at.get(p["model"], -REST_SECONDS) < REST_SECONDS)
    for p in providers:
        started = False
        try:
            async for event in _call(p, messages, tools):
                started = True
                yield event
            _failed_at.pop(p["model"], None)
            return
        except (LLMError, httpx2.HTTPError) as e:
            log.warning("AI model %s failed: %s %s", p["model"], type(e).__name__, e)
            _failed_at[p["model"]] = time.monotonic()
            if started:  # half a reply is already on screen, so do not start over
                break
    raise LLMError("The AI service is busy. Please try again in a minute.")


async def _call(p: dict, messages: list[dict], tools: list[dict]) -> AsyncIterator[tuple[str, object]]:
    body = {"model": p["model"], "messages": _messages_for(p["name"], messages), "tools": tools,
            "stream": True, "stream_options": {"include_usage": True}, "reasoning_effort": "low"}
    calls: dict[int, dict] = {}
    usage = {"prompt_tokens": 0, "completion_tokens": 0}
    async with httpx2.AsyncClient(timeout=httpx2.Timeout(SILENCE_LIMIT, connect=10)) as http:
        async with http.stream("POST", p["url"], json=body, headers={"Authorization": f"Bearer {p['key']}"}) as r:
            if r.status_code != 200:
                detail = (await r.aread()).decode(errors="replace")[:300]
                raise LLMError(f"HTTP {r.status_code}: {detail}")
            async for line in r.aiter_lines():
                if not line.startswith("data:") or line.strip() == "data: [DONE]":
                    continue
                chunk = json.loads(line[5:])
                if chunk.get("error"):
                    raise LLMError(str(chunk["error"])[:300])
                if chunk.get("usage"):
                    usage = {k: chunk["usage"].get(k) or 0 for k in usage}
                for choice in chunk.get("choices") or []:
                    delta = choice.get("delta") or {}
                    if delta.get("content"):
                        yield "text", delta["content"]
                    for piece in delta.get("tool_calls") or []:
                        _join(calls, piece)
    yield "done", {"tool_calls": list(calls.values()), "usage": usage, "model": p["model"]}


def _join(calls: dict[int, dict], piece: dict) -> None:
    """A tool call can arrive in several pieces. Put them back together."""
    index = piece.get("index")
    if index is None:  # some models leave it out: a new id means a new call
        same = [i for i, c in calls.items() if piece.get("id") and c["id"] == piece["id"]]
        index = same[0] if same else (len(calls) if piece.get("id") or not calls else max(calls))
    call = calls.setdefault(index, {"id": f"call_{index}", "type": "function", "function": {"name": "", "arguments": ""}})
    if piece.get("id"):
        call["id"] = piece["id"]
    if piece.get("extra_content"):
        call["extra_content"] = piece["extra_content"]
    fn = piece.get("function") or {}
    call["function"]["name"] += fn.get("name") or ""
    call["function"]["arguments"] += fn.get("arguments") or ""
