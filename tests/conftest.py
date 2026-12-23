import os
import tempfile

# Use a throwaway database unless TEST_DATABASE_URL points at a real Postgres.
os.environ["DATABASE_URL"] = os.getenv("TEST_DATABASE_URL") or f"sqlite:///{tempfile.mkdtemp()}/test.db"

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


class McpUser:
    """Talks to /mcp exactly like an outside client: JSON-RPC over HTTP with a bearer token."""

    def __init__(self, client, **profile):
        self.client = client
        r = client.post("/api/eval/token", json={"diet": "nonveg", "allergens": [], "city": "Bengaluru", **profile})
        assert r.status_code == 200, r.text
        self.token = r.json()["token"]
        self.headers = {"Authorization": f"Bearer {self.token}"}

    def rpc(self, method, params=None):
        r = self.client.post("/mcp", headers={**self.headers, "Accept": "application/json, text/event-stream"},
                             json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}})
        assert r.status_code == 200, r.text
        return r.json()["result"]

    def call(self, tool, **arguments):
        result = self.rpc("tools/call", {"name": tool, "arguments": arguments})
        assert not result.get("isError"), result
        return result["structuredContent"]

    def fail(self, tool, **arguments):
        result = self.rpc("tools/call", {"name": tool, "arguments": arguments})
        assert result.get("isError"), f"{tool} should have been refused: {result}"
        return result["content"][0]["text"]


@pytest.fixture
def user(client):
    return lambda **profile: McpUser(client, **profile)
