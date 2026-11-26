"""API web do copiloto (FastAPI) + a tela de chat.

Rodar local:  uv run uvicorn store_copilot.api:app --reload
Abrir:        http://localhost:8000

Rotas:
  GET  /             tela de chat
  POST /api/chat     {"message": "...", "session_id": "..." opcional}
  POST /api/reset    {"session_id": "..."}
  GET  /api/health   status e quanto já gastou hoje
"""

from __future__ import annotations

import asyncio
import os
import time
import uuid
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path

import anthropic
import mcp
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import mcp_server
from .agent import StoreAgent, mcp_tools_to_claude
from .guard import Blocked, CostGuard

load_dotenv()
STATIC = Path(__file__).parent / "static"
MAX_QUESTIONS_PER_SESSION = 10
SESSION_IDLE_S = 3600
MAX_SESSIONS = 500


@dataclass
class Session:
    agent: StoreAgent
    questions: int = 0
    last_used: float = field(default_factory=time.monotonic)


class ChatIn(BaseModel):
    message: str
    session_id: str | None = None


class ResetIn(BaseModel):
    session_id: str


@asynccontextmanager
async def lifespan(app: FastAPI):
    # O servidor MCP roda no mesmo processo (transporte em memória).
    # É o mesmo servidor do chat do terminal; só muda o jeito de conectar.
    async with mcp.Client(mcp_server.server) as mcp_client:
        app.state.mcp = mcp_client
        app.state.tools = mcp_tools_to_claude((await mcp_client.list_tools()).tools)
        app.state.claude = anthropic.AsyncAnthropic()
        app.state.sessions: dict[str, Session] = {}
        app.state.guard = CostGuard(daily_budget_usd=float(os.getenv("DAILY_BUDGET_USD", "1.00")))
        app.state.busy = asyncio.Semaphore(4)  # no máximo 4 perguntas sendo respondidas ao mesmo tempo
        yield


app = FastAPI(title="Store Copilot", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


def client_ip(request: Request) -> str:
    # Atrás de um proxy (Render, Fly...), o IP real vem nesse cabeçalho.
    forwarded = request.headers.get("x-forwarded-for")
    return forwarded.split(",")[0].strip() if forwarded else (request.client.host if request.client else "?")


def get_session(app_state, session_id: str | None) -> tuple[str, Session]:
    sessions: dict[str, Session] = app_state.sessions
    now = time.monotonic()
    for sid in [s for s, sess in sessions.items() if now - sess.last_used > SESSION_IDLE_S]:
        del sessions[sid]  # limpa conversas abandonadas
    if session_id in sessions:
        return session_id, sessions[session_id]
    if len(sessions) >= MAX_SESSIONS:
        raise HTTPException(503, "Muitas conversas abertas agora. Tente em alguns minutos.")
    sid = uuid.uuid4().hex
    sessions[sid] = Session(StoreAgent(app_state.mcp, app_state.tools, client=app_state.claude))
    return sid, sessions[sid]


@app.get("/")
async def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/health")
async def health(request: Request):
    guard: CostGuard = request.app.state.guard
    return {"ok": True, "spent_today_usd": round(guard.spent_today, 4), "budget_usd": guard.daily_budget_usd}


@app.post("/api/chat")
async def chat(body: ChatIn, request: Request):
    state = request.app.state
    try:
        state.guard.check(client_ip(request), body.message)
    except Blocked as exc:
        raise HTTPException(429, str(exc)) from None

    session_id, session = get_session(state, body.session_id)
    if session.questions >= MAX_QUESTIONS_PER_SESSION:
        raise HTTPException(429, "Esta conversa chegou ao limite. Comece uma nova.")

    async with state.busy:
        try:
            result = await asyncio.wait_for(session.agent.ask(body.message.strip()), 120)
        except anthropic.APIError:
            raise HTTPException(502, "O modelo está indisponível agora. Tente de novo.") from None
        except TimeoutError:
            raise HTTPException(504, "Demorou demais para responder. Tente de novo.") from None

    session.questions += 1
    session.last_used = time.monotonic()
    state.guard.record(result.cost_usd)
    return {
        "session_id": session_id,
        "answer": result.text,
        "tool_calls": [{"name": c.name, "input": c.input, "is_error": c.is_error} for c in result.tool_calls],
        "steps": result.steps,
        "cost_usd": round(result.cost_usd, 5),
        "stopped_early": result.stopped_early,
        "questions_left": MAX_QUESTIONS_PER_SESSION - session.questions,
    }


@app.post("/api/reset")
async def reset(body: ResetIn, request: Request):
    request.app.state.sessions.pop(body.session_id, None)
    return {"ok": True}
