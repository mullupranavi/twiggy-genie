"""Puts the pieces together. Start with: uvicorn app.main:app --reload"""
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .api import router
from .attacks import router as attacks_router
from .chat_api import router as chat_router
from .db import init_db
from .errors import RuleError
from .mcp_server import mcp_app

STATIC = Path(__file__).parent / "static"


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


@app.get("/", include_in_schema=False)
def website() -> FileResponse:
    return FileResponse(STATIC / "index.html")


@app.get("/fool", include_in_schema=False)
def fool_page() -> FileResponse:
    return FileResponse(STATIC / "fool.html")


app.include_router(router)
app.include_router(chat_router)
app.include_router(attacks_router)
app.mount("/static", StaticFiles(directory=STATIC), name="static")
app.mount("/", mcp_app)  # last, so it only gets paths nobody else handled (/mcp)
