"""Asks every AI model in the list one small question and prints what went wrong, if anything.

Run: python check_ai.py      (your secret key is never printed)
"""
import time

import httpx2

from app.config import LLM_PROVIDERS

TOOL = {"type": "function", "function": {
    "name": "search", "description": "Search dishes",
    "parameters": {"type": "object", "properties": {"query": {"type": "string"}}}}}


def ask(p: dict, label: str, **extra) -> None:
    began = time.monotonic()
    try:
        r = httpx2.post(p["url"], headers={"Authorization": f"Bearer {p['key']}"}, timeout=20,
                        json={"model": p["model"], "messages": [{"role": "user", "content": "Find dosa"}], **extra})
        result = "OK" if r.status_code == 200 else f"HTTP {r.status_code}: {' '.join(r.text.split())[:400]}"
    except httpx2.HTTPError as e:
        result = f"{type(e).__name__}: {e}"
    print(f"  {label}: {result.replace(p['key'], '***')}  ({time.monotonic() - began:.1f} s)")


for p in LLM_PROVIDERS:
    print(f"\n{p['name']} ({p['model']})")
    if p["key"]:
        ask(p, "with tools", tools=[TOOL], reasoning_effort="low")
    else:
        print("  no key in .env")
