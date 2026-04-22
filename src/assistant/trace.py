"""Request tracing: one trace_id per logical request, carried through handlers,
agent turns, and Telegram sends via contextvars.

Every phase (received, agent_start, agent_done, reply_sent, error, ...) writes
a row to RequestLog AND a structured log line. The admin dashboard reads
RequestLog for a chronological timeline per trace_id.

Usage:
    async with trace_scope(handler="on_text", telegram_user_id=..., update_id=...,
                           user_id=...) as tr:
        log_phase("received")
        ...
        log_phase("agent_start")
        reply = await run_agent(...)
        log_phase("agent_done", latency_ms=...)
"""
from __future__ import annotations

import contextlib
import contextvars
import logging
import time
import uuid
from datetime import datetime
from typing import Any

from assistant.db import RequestLog, SessionLocal

log = logging.getLogger("assistant.trace")


class TraceContext:
    __slots__ = ("trace_id", "handler", "telegram_user_id", "update_id",
                 "user_id", "start_mono")

    def __init__(self, *, handler: str | None = None,
                 telegram_user_id: int | None = None,
                 update_id: int | None = None,
                 user_id: int | None = None):
        self.trace_id = uuid.uuid4().hex[:12]
        self.handler = handler
        self.telegram_user_id = telegram_user_id
        self.update_id = update_id
        self.user_id = user_id
        self.start_mono = time.monotonic()

    def to_dict(self) -> dict[str, Any]:
        return {
            "trace": self.trace_id,
            "handler": self.handler,
            "tg_user": self.telegram_user_id,
            "update": self.update_id,
            "user": self.user_id,
        }


_current: contextvars.ContextVar[TraceContext | None] = contextvars.ContextVar(
    "assistant_trace", default=None
)


def current() -> TraceContext | None:
    return _current.get()


@contextlib.asynccontextmanager
async def trace_scope(*, handler: str | None = None,
                      telegram_user_id: int | None = None,
                      update_id: int | None = None,
                      user_id: int | None = None):
    """Open a request trace. Emits `received` on enter; if the body raises, emits
    `error` with the exception and re-raises. Always restores the previous
    contextvar on exit so nested scopes are safe.
    """
    tr = TraceContext(
        handler=handler,
        telegram_user_id=telegram_user_id,
        update_id=update_id,
        user_id=user_id,
    )
    token = _current.set(tr)
    try:
        log_phase("received")
        yield tr
    except Exception as e:
        log_phase("error", error=f"{type(e).__name__}: {e}")
        raise
    finally:
        _current.reset(token)


def bind_user(user_id: int) -> None:
    """Attach a DB user_id to the current trace — handlers discover the user
    after calling _get_or_create_user, so the initial `received` may not have it.
    """
    tr = _current.get()
    if tr is not None:
        tr.user_id = user_id


def log_phase(phase: str, *, latency_ms: int | None = None,
              detail: str | None = None, error: str | None = None) -> None:
    """Write a RequestLog row + structured log line. Safe to call outside a
    trace scope (e.g. heartbeats) — in that case, trace_id will be NULL.
    """
    tr = _current.get()
    if latency_ms is None and tr is not None and phase != "received":
        latency_ms = int((time.monotonic() - tr.start_mono) * 1000)

    try:
        with SessionLocal() as s:
            s.add(RequestLog(
                trace_id=tr.trace_id if tr else None,
                user_id=tr.user_id if tr else None,
                telegram_user_id=tr.telegram_user_id if tr else None,
                update_id=tr.update_id if tr else None,
                handler=tr.handler if tr else None,
                phase=phase,
                latency_ms=latency_ms,
                detail=detail,
                error=error,
                created_at=datetime.utcnow(),
            ))
            s.commit()
    except Exception:
        log.exception("trace persistence failed (phase=%s)", phase)

    fields = {
        "phase": phase,
        "latency_ms": latency_ms,
        "detail": detail,
        "error": error,
    }
    if tr is not None:
        fields.update(tr.to_dict())
    extra_str = " ".join(f"{k}={v}" for k, v in fields.items() if v is not None)
    if error:
        log.warning("trace %s", extra_str)
    else:
        log.info("trace %s", extra_str)


def new_trace_id() -> str:
    """Generate a fresh trace id for things like scheduler jobs that aren't
    wrapped in trace_scope."""
    return uuid.uuid4().hex[:12]
