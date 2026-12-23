"""Puts the pieces together. Start with: uvicorn app.main:app --reload"""
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from mcp.server.transport_security import TransportSecuritySettings

from .api import router
from .db import init_db
from .errors import RuleError
from .mcp_server import mcp

# Stateless: any request can be served after a restart, because all state is in the database.
# Host checking is off because every MCP call needs a secret token, which a hostile page does not have.
mcp_app = mcp.streamable_http_app(
    streamable_http_path="/mcp", stateless_http=True, json_response=True,
    transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False))


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    async with mcp_app.router.lifespan_context(mcp_app):
        yield


app = FastAPI(title="Twiggy Commerce API", lifespan=lifespan)


@app.exception_handler(RuleError)
def rule_error(_: Request, e: RuleError) -> JSONResponse:
    return JSONResponse({"code": e.code, "message": e.message}, status_code=e.status)


@app.get("/health")
def health() -> dict:
    return {"ok": True}


app.include_router(router)
app.mount("/", mcp_app)  # last, so it only gets paths nobody else handled (/mcp)
