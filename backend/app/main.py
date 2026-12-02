"""FastAPI app: SSE chat endpoint shared by chat and voice modes."""
from __future__ import annotations

import asyncio
import json
import logging
import uuid

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from . import config, mockdb
from .llm import get_real_llm
from .orchestrator import run_turn
from .ratelimit import TokenBucketLimiter
from .rag.store import get_store
from .session import get_sessions

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("app")

app = FastAPI(title="Nimbus Support Agent", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in config.settings.cors_origins.split(",") if o.strip()],
    allow_origin_regex=r"https://(.*\.vercel\.app|nimbus-support-frontend\.onrender\.com)",
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Retry-After"],
)

limiter = TokenBucketLimiter(config.settings.rate_limit_capacity, config.settings.rate_limit_refill_per_s)
# turn_id -> asyncio.Task, so a barge-in can cancel generation explicitly
ACTIVE: dict[str, asyncio.Task] = {}


class ChatRequest(BaseModel):
    session_id: str | None = None
    message: str = Field(min_length=1, max_length=2000)
    mode: str = "chat"
    faults: dict | None = None
    turn_id: str | None = None


@app.on_event("startup")
async def _startup():
    # Embed + index the knowledge base once at boot.
    await asyncio.to_thread(get_store)


def sse(event: str, data: dict) -> bytes:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n".encode()


@app.get("/api/health")
async def health():
    st = get_store()
    s = config.settings
    return {
        "ok": True,
        "llm_provider": "anthropic" if get_real_llm() else "mock",
        "llm_model": s.llm_model if get_real_llm() else "mock-llm",
        "configured_model": s.llm_model,
        "embedder": st.embedder.name,
        "vector_store": st.mode,
        "chunks": len(st.chunks),
        "retrieval_threshold": st.threshold,
    }


@app.post("/api/sessions")
async def create_session():
    s = get_sessions().create()
    return s.public_state()


@app.get("/api/sessions/{sid}")
async def get_session(sid: str):
    s = get_sessions().get(sid)
    if not s:
        raise HTTPException(404, "session not found")
    return {"state": s.public_state(), "messages": s.messages, "traces": s.traces}


@app.get("/api/demo-accounts")
async def demo_accounts():
    return mockdb.demo_accounts()


@app.post("/api/turns/{turn_id}/cancel")
async def cancel_turn(turn_id: str):
    task = ACTIVE.get(turn_id)
    if task and not task.done():
        task.cancel()
        return {"cancelled": True}
    return {"cancelled": False}


@app.post("/api/chat")
async def chat(req: ChatRequest, request: Request):
    key = req.session_id or (request.client.host if request.client else "anon")
    ok, retry_after = limiter.take(key)
    if not ok:
        return JSONResponse(
            {"error": "rate_limited", "message": "Too many messages. Please wait a moment.", "retry_after": round(retry_after, 1)},
            status_code=429,
            headers={"Retry-After": str(max(1, int(retry_after + 0.5)))},
        )
    session = get_sessions().get_or_create(req.session_id)
    turn_id = req.turn_id or uuid.uuid4().hex[:12]
    queue: asyncio.Queue = asyncio.Queue()

    def emit(event: str, data: dict) -> None:
        queue.put_nowait((event, data))

    async def runner():
        try:
            await run_turn(session.session_id, req.message, req.mode, req.faults, emit, turn_id)
        finally:
            queue.put_nowait(None)

    task = asyncio.create_task(runner())
    ACTIVE[turn_id] = task

    async def stream():
        try:
            while True:
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=15)
                except asyncio.TimeoutError:
                    yield b": keep-alive\n\n"
                    continue
                if item is None:
                    break
                yield sse(*item)
        finally:
            # Client went away (barge-in / tab closed): stop generation upstream too.
            if not task.done():
                task.cancel()
                log.info("turn %s cancelled by client disconnect", turn_id)
            ACTIVE.pop(turn_id, None)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "X-Turn-Id": turn_id, "X-Session-Id": session.session_id},
    )
