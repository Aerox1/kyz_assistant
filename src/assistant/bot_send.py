"""Retry wrappers around Telegram send operations.

Rationale: one transient httpx connect blip shouldn't lose a reply. We retry
NetworkError/TimedOut up to N times with exponential backoff, then give up
cleanly (log + `reply_sent` trace phase with error so the dashboard shows it
instead of the user getting silence).

Every helper here emits a `reply_sent` trace phase on success, or a
`reply_failed` phase on final failure. The caller doesn't need to know about
telegram.error.* classes.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from telegram import Bot, Message as TgMessage
from telegram.error import NetworkError, RetryAfter, TimedOut

from assistant.trace import log_phase

log = logging.getLogger(__name__)

MAX_ATTEMPTS = 3
BASE_DELAY_S = 0.4  # 0.4, 0.8, 1.6


async def _retrying(op_name: str, coro_factory, *, detail: str | None = None) -> Any:
    """Run `coro_factory()` up to MAX_ATTEMPTS times, retrying on transient
    network errors. RetryAfter is honored literally (sleep retry_after seconds,
    but cap it). Returns the awaited result, or re-raises the final error.
    """
    last_err: Exception | None = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            result = await coro_factory()
            log_phase("reply_sent", detail=f"{op_name} attempt={attempt}"
                      + (f" {detail}" if detail else ""))
            return result
        except RetryAfter as e:
            wait = min(float(getattr(e, "retry_after", 1) or 1), 10.0)
            log.warning("%s rate-limited: retry after %.1fs (attempt %d/%d)",
                        op_name, wait, attempt, MAX_ATTEMPTS)
            last_err = e
            await asyncio.sleep(wait)
        except (NetworkError, TimedOut) as e:
            last_err = e
            if attempt >= MAX_ATTEMPTS:
                break
            delay = BASE_DELAY_S * (2 ** (attempt - 1))
            log.warning("%s transient error (attempt %d/%d): %s — retrying in %.2fs",
                        op_name, attempt, MAX_ATTEMPTS, e, delay)
            await asyncio.sleep(delay)
        except Exception as e:
            # non-transient: don't retry
            last_err = e
            break

    err_str = f"{type(last_err).__name__}: {last_err}" if last_err else "unknown"
    log_phase("reply_failed", error=err_str, detail=op_name)
    log.error("%s failed after %d attempt(s): %s", op_name, MAX_ATTEMPTS, last_err)
    if last_err is not None:
        raise last_err


async def send_text(bot: Bot, chat_id: int, text: str, **kwargs) -> TgMessage | None:
    """Send a new message with retry. Returns the Message on success, None if
    all attempts failed and the caller wants to proceed anyway."""
    try:
        return await _retrying(
            "send_message",
            lambda: bot.send_message(chat_id=chat_id, text=text, **kwargs),
            detail=f"chat={chat_id} len={len(text)}",
        )
    except Exception:
        return None


async def reply_text(message: TgMessage, text: str, **kwargs) -> TgMessage | None:
    """reply_text with retry. Returns the sent Message or None on total failure."""
    try:
        return await _retrying(
            "reply_text",
            lambda: message.reply_text(text, **kwargs),
            detail=f"chat={message.chat_id} len={len(text)}",
        )
    except Exception:
        return None


async def edit_text(message: TgMessage, text: str, **kwargs) -> TgMessage | None:
    """edit_text with retry. Falls back to a fresh reply if the edit target
    is gone (e.g. user deleted the message) — caller gets the new Message."""
    try:
        return await _retrying(
            "edit_text",
            lambda: message.edit_text(text, **kwargs),
            detail=f"chat={message.chat_id} len={len(text)}",
        )
    except Exception:
        # Last-ditch fallback: try a fresh reply. If that also fails, give up.
        try:
            return await _retrying(
                "edit_text_fallback_reply",
                lambda: message.reply_text(text, **kwargs),
                detail=f"chat={message.chat_id} len={len(text)}",
            )
        except Exception:
            return None
