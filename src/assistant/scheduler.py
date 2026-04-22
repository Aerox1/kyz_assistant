"""APScheduler jobs:
- fire_due_reminders: every minute, send reminders that are due (and reschedule recurrences)
- poll_active_calls: every 30s, update status of in-flight Retell calls and post a summary
  to the requester once the call ends.
- memory_review_nightly: once per day, consolidate each active user's long-term memories
  (dedupe, bump evidence on repeated facts, queue destructive ops for admin review).
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from telegram import Bot

from assistant.agent import run_agent_daily_brief, run_agent_post_call
from assistant.config import settings
from assistant.db import Call, Reminder, SessionLocal, UsageLimit, User
from assistant.memory_review import run_memory_review_for_all_users
from assistant.retell_client import RetellError, get_call as retell_get_call

log = logging.getLogger(__name__)


async def fire_due_reminders(bot: Bot) -> None:
    now = datetime.utcnow()
    with SessionLocal() as s:
        due = (
            s.query(Reminder)
            .filter(Reminder.active.is_(True), Reminder.due_at <= now)
            .all()
        )
        for r in due:
            user = s.query(User).filter(User.id == r.user_id).first()
            if not user:
                r.active = False
                continue
            try:
                await bot.send_message(
                    chat_id=user.telegram_user_id,
                    text=f"⏰ {r.text}",
                )
            except Exception:
                log.exception("failed to send reminder %s", r.id)
                continue
            r.last_fired_at = now
            if r.recurrence == "daily":
                r.due_at = r.due_at + timedelta(days=1)
            elif r.recurrence == "weekly":
                r.due_at = r.due_at + timedelta(weeks=1)
            elif r.recurrence == "monthly":
                r.due_at = r.due_at + timedelta(days=30)
            else:
                r.active = False
        s.commit()


_ACTIVE_CALL_STATUSES = {"pending", "dialing", "in_progress"}


async def poll_active_calls(bot: Bot) -> None:
    """Fetch updated state for every in-flight Retell call and post a summary when ended."""
    if not settings.retell_api_key:
        return

    with SessionLocal() as s:
        rows = (
            s.query(Call)
            .filter(Call.status.in_(_ACTIVE_CALL_STATUSES), Call.retell_call_id.isnot(None))
            .all()
        )
        pending_ids = [(c.id, c.retell_call_id, c.user_id) for c in rows]

    for call_db_id, retell_id, user_id in pending_ids:
        try:
            data = await retell_get_call(retell_id)
        except RetellError as e:
            log.warning("get_call %s failed: %s", retell_id, e)
            # 404 → the Retell call doesn't exist (test fixture or Retell purge).
            # Mark failed locally so we stop polling.
            if e.status == 404:
                with SessionLocal() as s:
                    c = s.query(Call).filter(Call.id == call_db_id).first()
                    if c:
                        c.status = "failed"
                        if not c.ended_at:
                            c.ended_at = datetime.utcnow()
                        s.commit()
            continue
        except Exception:
            log.exception("get_call unexpected failure")
            continue

        # Retell v2: call_status is one of "registered" | "ongoing" | "ended" | "error"
        retell_status = (data.get("call_status") or "").lower()
        status_map = {
            "registered": "dialing",
            "ongoing": "in_progress",
            "ended": "ended",
            "error": "failed",
        }
        local_status = status_map.get(retell_status, "in_progress")

        transcript = data.get("transcript") or ""
        analysis = data.get("call_analysis") or {}
        summary = analysis.get("call_summary") or data.get("summary") or ""
        duration_ms = data.get("duration_ms") or 0
        duration_seconds = int(duration_ms / 1000) if duration_ms else None

        just_ended = local_status in {"ended", "failed"}

        with SessionLocal() as s:
            c = s.query(Call).filter(Call.id == call_db_id).first()
            if not c:
                continue
            previously_ended = c.status in {"ended", "failed"}
            c.status = local_status
            if transcript:
                c.transcript = transcript
            if summary:
                c.summary = summary
            if duration_seconds is not None:
                c.duration_seconds = duration_seconds
            if just_ended and not c.ended_at:
                c.ended_at = datetime.utcnow()
                # Bump daily usage
                if duration_seconds:
                    limit = s.query(UsageLimit).filter(UsageLimit.user_id == c.user_id).first()
                    if limit:
                        if limit.last_reset_at and limit.last_reset_at.date() != datetime.utcnow().date():
                            limit.calls_today = 0
                            limit.minutes_today = 0
                            limit.last_reset_at = datetime.utcnow()
                        limit.calls_today = (limit.calls_today or 0) + 1
                        limit.minutes_today = (limit.minutes_today or 0) + (duration_seconds // 60)
            s.commit()
            requester = s.query(User).filter(User.id == c.user_id).first()
            tg_id = requester.telegram_user_id if requester else None
            requester_user_id = requester.id if requester else None

        if just_ended and not previously_ended and tg_id:
            await _deliver_post_call_notification(
                bot,
                user_id=requester_user_id,
                call_db_id=call_db_id,
                tg_id=tg_id,
                local_status=local_status,
                duration_seconds=duration_seconds,
                summary=summary,
            )


async def _deliver_post_call_notification(
    bot: Bot,
    *,
    user_id: int,
    call_db_id: int,
    tg_id: int,
    local_status: str,
    duration_seconds: int | None,
    summary: str,
) -> None:
    """Ask the agent to compose the post-call message; fall back to a plain template
    if Claude is unavailable or errors out. The agent has tools, so it may also
    take follow-up actions (reminders, memory, tasks) as part of the same turn.
    """
    agent_reply: str | None = None
    try:
        agent_reply = await run_agent_post_call(user_id, call_db_id)
    except Exception:
        log.exception("run_agent_post_call failed — using fallback template")

    if agent_reply:
        text = agent_reply
        parse_mode = None  # agent output may contain markdown; leaving plain is safer
    else:
        dur = (
            f"{duration_seconds // 60}m {duration_seconds % 60}s"
            if duration_seconds else "?"
        )
        head = "📞 Call ended" if local_status == "ended" else "⚠️ Call failed"
        parts = [f"{head} — {dur}"]
        if summary:
            parts.append(f"\n*Summary:*\n{summary}")
        text = "\n".join(parts)
        parse_mode = "Markdown"

    try:
        await bot.send_message(chat_id=tg_id, text=text, parse_mode=parse_mode)
    except Exception:
        log.exception("failed to send call summary to user")


async def memory_review_nightly() -> None:
    """Nightly memory-consolidation pass across all approved users. Logs counts."""
    try:
        stats = await run_memory_review_for_all_users()
        log.info("memory review complete: %s", stats)
    except Exception:
        log.exception("memory review crashed")


async def send_daily_briefings(bot: Bot) -> None:
    """Every 10 minutes, check which approved users just crossed their local briefing hour
    and haven't received today's brief yet, then ask the agent to compose and deliver one.
    """
    now_utc = datetime.now(ZoneInfo("UTC"))

    with SessionLocal() as s:
        users = (
            s.query(User)
            .filter(User.status == "approved", User.briefing_enabled.is_(True))
            .all()
        )
        candidates: list[tuple[int, int, str]] = []
        for u in users:
            try:
                tz = ZoneInfo(u.timezone or "UTC")
            except Exception:
                tz = ZoneInfo("UTC")
            local_now = now_utc.astimezone(tz)
            target_hour = u.briefing_hour if u.briefing_hour is not None else 8
            if local_now.hour != target_hour:
                continue
            if u.last_briefing_at:
                last_local = u.last_briefing_at.replace(tzinfo=ZoneInfo("UTC")).astimezone(tz)
                if last_local.date() == local_now.date():
                    continue
            if not u.telegram_user_id:
                continue
            candidates.append((u.id, u.telegram_user_id, u.language or "en"))

    for user_id, tg_id, _lang in candidates:
        try:
            reply = await run_agent_daily_brief(user_id)
        except Exception:
            log.exception("daily brief agent failed for user %s", user_id)
            continue

        if not reply:
            continue

        try:
            await bot.send_message(chat_id=tg_id, text=reply)
        except Exception:
            log.exception("failed to deliver daily brief to %s", tg_id)
            continue

        with SessionLocal() as s:
            u = s.query(User).filter(User.id == user_id).first()
            if u:
                u.last_briefing_at = datetime.utcnow()
                s.commit()


def build_scheduler(bot: Bot) -> AsyncIOScheduler:
    sched = AsyncIOScheduler()
    sched.add_job(fire_due_reminders, "interval", seconds=60, args=[bot], id="reminders")
    sched.add_job(poll_active_calls, "interval", seconds=30, args=[bot], id="poll_calls")
    sched.add_job(
        send_daily_briefings,
        "interval",
        minutes=10,
        args=[bot],
        id="daily_briefings",
    )
    # 03:17 UTC — pick an odd minute to avoid aligning with any external cron hotspot.
    sched.add_job(
        memory_review_nightly,
        trigger=CronTrigger(hour=3, minute=17),
        id="memory_review",
    )
    return sched
