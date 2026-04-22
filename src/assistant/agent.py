"""Claude Agent SDK wrapper — per-user tools, conversation-history-in-prompt.

Each incoming user message triggers `run_agent_turn()`, which:
1. Builds tools closed over the user's id so they only touch that user's data
2. Loads recent conversation history from the DB
3. Calls the SDK's `query()` with a system prompt + history + current message
4. Returns concatenated assistant text
"""
from __future__ import annotations

import json
import logging
import os
from datetime import datetime
from typing import Any

from assistant.config import settings

log = logging.getLogger(__name__)
from assistant.db import (
    Call,
    Contact,
    FeatureTicket,
    Message,
    Reminder,
    SessionLocal,
    Task,
    UsageLimit,
    User,
    UserMemory,
)
from assistant.retell_client import RetellError, create_phone_call
from assistant import astrology as _astro
from assistant import web_search as _ws

# Claude Agent SDK will read ANTHROPIC_API_KEY from env if set; otherwise it
# falls back to Claude Code's local OAuth credentials on this machine.
if settings.anthropic_api_key:
    os.environ.setdefault("ANTHROPIC_API_KEY", settings.anthropic_api_key)

from claude_agent_sdk import (  # noqa: E402
    ClaudeAgentOptions,
    create_sdk_mcp_server,
    query,
    tool,
)


# ---------- Tool factory (closed over user_id) ----------

def _build_tools(user_id: int):
    @tool(
        "add_task",
        "Add a new task to the user's task list. Use when the user says things like 'remind me to...' (non-time-based), 'add a task', 'I need to...', or mentions a to-do.",
        {
            "title": str,
            "due_at": str,
            "priority": str,
            "description": str,
        },
    )
    async def add_task(args: dict[str, Any]) -> dict[str, Any]:
        due = _parse_dt(args.get("due_at"))
        with SessionLocal() as s:
            t = Task(
                user_id=user_id,
                title=args["title"],
                description=args.get("description"),
                due_at=due,
                priority=args.get("priority") or "normal",
            )
            s.add(t)
            s.commit()
            s.refresh(t)
            return _text(f"Added task #{t.id}: {t.title}")

    @tool(
        "list_tasks",
        "List the user's open tasks. Use when the user asks what they need to do, their tasks, their list, or for a brief.",
        {"status": str, "limit": int},
    )
    async def list_tasks(args: dict[str, Any]) -> dict[str, Any]:
        status = args.get("status") or "open"
        limit = args.get("limit") or 50
        with SessionLocal() as s:
            rows = (
                s.query(Task)
                .filter(Task.user_id == user_id, Task.status == status)
                .order_by(Task.due_at.is_(None), Task.due_at.asc(), Task.created_at.desc())
                .limit(limit)
                .all()
            )
            if not rows:
                return _text("No tasks.")
            lines = []
            for t in rows:
                due = f" — due {t.due_at.strftime('%Y-%m-%d %H:%M')}" if t.due_at else ""
                lines.append(f"#{t.id} [{t.priority}] {t.title}{due}")
            return _text("\n".join(lines))

    @tool(
        "complete_task",
        "Mark a task as done by its id.",
        {"task_id": int},
    )
    async def complete_task(args: dict[str, Any]) -> dict[str, Any]:
        tid = int(args["task_id"])
        with SessionLocal() as s:
            t = s.query(Task).filter(Task.id == tid, Task.user_id == user_id).first()
            if not t:
                return _text(f"No task #{tid}.")
            t.status = "done"
            t.completed_at = datetime.utcnow()
            s.commit()
            return _text(f"Completed task #{t.id}: {t.title}")

    @tool(
        "add_reminder",
        "Schedule a time-based reminder. Use for anything with a specific time. `due_at` must be an ISO datetime like '2026-04-19T15:00:00'. `recurrence` is optional: 'daily' | 'weekly' | 'monthly'.",
        {
            "text": str,
            "due_at": str,
            "recurrence": str,
        },
    )
    async def add_reminder(args: dict[str, Any]) -> dict[str, Any]:
        due = _parse_dt(args.get("due_at"))
        if not due:
            return _text("I need a valid due time in ISO format like 2026-04-19T15:00:00.")
        with SessionLocal() as s:
            r = Reminder(
                user_id=user_id,
                text=args["text"],
                due_at=due,
                recurrence=args.get("recurrence") or None,
            )
            s.add(r)
            s.commit()
            s.refresh(r)
            return _text(f"Reminder set for {due.strftime('%Y-%m-%d %H:%M')}: {r.text}")

    @tool(
        "list_reminders",
        "List the user's active reminders.",
        {},
    )
    async def list_reminders(args: dict[str, Any]) -> dict[str, Any]:
        with SessionLocal() as s:
            rows = (
                s.query(Reminder)
                .filter(Reminder.user_id == user_id, Reminder.active.is_(True))
                .order_by(Reminder.due_at.asc())
                .all()
            )
            if not rows:
                return _text("No active reminders.")
            lines = [
                f"#{r.id} {r.due_at.strftime('%Y-%m-%d %H:%M')} — {r.text}"
                + (f" ({r.recurrence})" if r.recurrence else "")
                for r in rows
            ]
            return _text("\n".join(lines))

    @tool(
        "add_contact",
        "Save a contact (for future calls or messages).",
        {"name": str, "phone": str, "email": str, "language": str, "notes": str},
    )
    async def add_contact(args: dict[str, Any]) -> dict[str, Any]:
        with SessionLocal() as s:
            c = Contact(
                user_id=user_id,
                name=args["name"],
                phone=args.get("phone"),
                email=args.get("email"),
                language=args.get("language"),
                notes=args.get("notes"),
            )
            s.add(c)
            s.commit()
            s.refresh(c)
            return _text(f"Saved contact #{c.id}: {c.name}")

    @tool(
        "find_contact",
        (
            "Search the user's saved contacts by name (fuzzy, case-insensitive). "
            "Returns up to 5 matches with id, name, phone, and preferred language. "
            "Call this BEFORE place_call to resolve a name to a contact_id. If "
            "zero matches, ask the user for the phone number and call add_contact "
            "to save it. If multiple matches, ask the user to disambiguate."
        ),
        {"query": str},
    )
    async def find_contact(args: dict[str, Any]) -> dict[str, Any]:
        q = f"%{args['query'].strip()}%"
        with SessionLocal() as s:
            rows = (
                s.query(Contact)
                .filter(Contact.user_id == user_id, Contact.name.ilike(q))
                .limit(5)
                .all()
            )
            if not rows:
                return _text("No matches.")
            return _text("\n".join(
                f"#{c.id} {c.name} — {c.phone or '(no phone)'} · lang={c.language or 'unknown'}"
                for c in rows
            ))

    @tool(
        "save_memory",
        (
            "Save a long-term fact/preference about the user that will be injected into "
            "future conversations. Use for stable info the user reveals: their job, family, "
            "habits, preferences, locations, recurring projects, etc. Do NOT use for "
            "short-term context or today's agenda — those belong in tasks/reminders. "
            "`category` must be one of: personal_facts, preferences, relationships, "
            "locations, projects, general. `importance` is 1 (low) to 5 (critical). "
            "If a near-duplicate memory already exists, this tool bumps its evidence "
            "count instead of creating a new row."
        ),
        {"category": str, "content": str, "importance": int},
    )
    async def save_memory(args: dict[str, Any]) -> dict[str, Any]:
        valid = {"personal_facts", "preferences", "relationships", "locations", "projects", "general"}
        category = args.get("category") or "general"
        if category not in valid:
            category = "general"
        importance = int(args.get("importance") or 2)
        importance = max(1, min(5, importance))
        content = (args.get("content") or "").strip()
        if not content:
            return _text("Nothing to save — content was empty.")
        with SessionLocal() as s:
            # Cheap dedupe: exact-match content in the same category for this user.
            # Case-insensitive, trimmed. Also case-insensitive substring in either
            # direction catches "works at Acme" vs "user works at Acme corp".
            existing = _find_similar_memory(s, user_id=user_id, category=category, content=content)
            if existing:
                existing.evidence_count = (existing.evidence_count or 1) + 1
                existing.last_referenced_at = datetime.utcnow()
                if importance > (existing.importance or 1):
                    existing.importance = importance
                existing.updated_at = datetime.utcnow()
                s.commit()
                return _text(
                    f"Reinforced memory #{existing.id} (evidence_count={existing.evidence_count})."
                )
            m = UserMemory(
                user_id=user_id,
                category=category,
                content=content[:2000],
                importance=importance,
                source="agent",
                last_referenced_at=datetime.utcnow(),
            )
            s.add(m)
            s.commit()
            s.refresh(m)
            return _text(f"Saved memory #{m.id} [{category}, importance={importance}].")

    @tool(
        "recall_memories",
        (
            "List the user's stored memories. Optional `category` filter. Calling "
            "this marks the returned memories as freshly referenced, which helps "
            "the nightly review keep relevant ones prioritized."
        ),
        {"category": str, "limit": int},
    )
    async def recall_memories(args: dict[str, Any]) -> dict[str, Any]:
        limit = int(args.get("limit") or 30)
        with SessionLocal() as s:
            q = s.query(UserMemory).filter(
                UserMemory.user_id == user_id,
                UserMemory.active.is_(True),
            )
            if args.get("category"):
                q = q.filter(UserMemory.category == args["category"])
            rows = (
                q.order_by(UserMemory.importance.desc(), UserMemory.created_at.desc())
                .limit(limit)
                .all()
            )
            if not rows:
                return _text("No memories stored.")
            now = datetime.utcnow()
            for m in rows:
                m.last_referenced_at = now
            s.commit()
            lines = [
                f"#{m.id} [{m.category}, imp={m.importance}, ev={m.evidence_count or 1}] {m.content}"
                for m in rows
            ]
            return _text("\n".join(lines))

    @tool(
        "update_memory",
        (
            "Update an existing memory by id when new info contradicts or extends "
            "what's stored. Any of content, importance, category. Also bumps the "
            "evidence count and last_referenced timestamp."
        ),
        {"memory_id": int, "content": str, "importance": int, "category": str},
    )
    async def update_memory(args: dict[str, Any]) -> dict[str, Any]:
        mid = int(args["memory_id"])
        with SessionLocal() as s:
            m = s.query(UserMemory).filter(UserMemory.id == mid, UserMemory.user_id == user_id).first()
            if not m:
                return _text(f"No memory #{mid}.")
            if args.get("content"):
                m.content = args["content"][:2000]
            if args.get("importance") is not None:
                m.importance = max(1, min(5, int(args["importance"])))
            if args.get("category"):
                valid = {"personal_facts", "preferences", "relationships", "locations", "projects", "general"}
                if args["category"] in valid:
                    m.category = args["category"]
            now = datetime.utcnow()
            m.updated_at = now
            m.last_referenced_at = now
            m.evidence_count = (m.evidence_count or 1) + 1
            s.commit()
            return _text(f"Updated memory #{mid} (evidence_count={m.evidence_count}).")

    @tool(
        "forget_memory",
        "Soft-delete (deactivate) a memory by id. Use when the user says to forget something.",
        {"memory_id": int},
    )
    async def forget_memory(args: dict[str, Any]) -> dict[str, Any]:
        mid = int(args["memory_id"])
        with SessionLocal() as s:
            m = s.query(UserMemory).filter(UserMemory.id == mid, UserMemory.user_id == user_id).first()
            if not m:
                return _text(f"No memory #{mid}.")
            m.active = False
            m.updated_at = datetime.utcnow()
            s.commit()
            return _text(f"Forgot memory #{mid}.")

    @tool(
        "place_call",
        (
            "Place an outbound phone call on the user's behalf via the voice agent. "
            "The call dials IMMEDIATELY — there is no admin approval step, so only "
            "call this tool once you have gathered everything below.\n\n"
            "BEFORE calling:\n"
            "1. Resolve WHO to call: call find_contact first. If 0 matches, ask the "
            "   user for the phone number and call add_contact to save it, then use "
            "   that contact_id. If 1 match, use it. If >1, ask the user to pick.\n"
            "2. Resolve WHAT to say: if the user's ask is vague (e.g. 'ask about the "
            "   project' without naming one, or 'set up a meeting' without a time "
            "   window), ask a clarifying question before calling this tool. The "
            "   voice agent cannot ask the user for more info mid-call.\n"
            "3. Confirm with the user you're about to dial.\n\n"
            "Args:\n"
            "- contact_id: id from find_contact (preferred — auto-picks language).\n"
            "- phone: E.164 number (e.g. +14155551234). Only if not saving a contact.\n"
            "- goal: one-sentence objective the voice agent must accomplish.\n"
            "- context: any background the voice agent needs (project names, dates, "
            "  deadlines, what the user has already discussed with this contact).\n"
            "- language: BCP-47 code the voice agent should speak on the call (e.g. "
            "  'en', 'es', 'fa'). Optional — defaults to the contact's saved "
            "  language, then the user's language."
        ),
        {
            "contact_id": int,
            "phone": str,
            "goal": str,
            "context": str,
            "language": str,
        },
    )
    async def place_call(args: dict[str, Any]) -> dict[str, Any]:
        goal = (args.get("goal") or "").strip()
        if not goal:
            return _text("I need a `goal` for the call (what should the voice agent accomplish?).")
        context_text = (args.get("context") or "").strip() or None
        contact_id = args.get("contact_id")
        phone = (args.get("phone") or "").strip() or None
        language = (args.get("language") or "").strip() or None
        contact_name = None
        contact_language = None

        if not settings.retell_from_number:
            return _text(
                "Calling is not yet enabled — the admin has not set RETELL_FROM_NUMBER. "
                "Tell the user I logged the request but cannot dial yet."
            )
        if not settings.retell_agent_id:
            return _text("Calling misconfigured: RETELL_AGENT_ID is not set.")

        with SessionLocal() as s:
            u = s.query(User).filter(User.id == user_id).first()
            user_name = (u.name if u else None) or "the user"
            user_language = (u.language if u else None) or "en"

            if contact_id:
                c = s.query(Contact).filter(
                    Contact.id == int(contact_id), Contact.user_id == user_id
                ).first()
                if not c:
                    return _text(f"No contact #{contact_id} for this user.")
                if not c.phone:
                    return _text(
                        f"Contact '{c.name}' has no phone number on file. Ask the user "
                        "for it and call add_contact first."
                    )
                phone = c.phone
                contact_name = c.name
                contact_language = c.language
                cid = c.id
            else:
                if not phone:
                    return _text("Provide either contact_id or phone.")
                cid = None

            # Default language: explicit param > contact preference > user preference > en
            call_language = language or contact_language or user_language or "en"

            # Usage cap check (still enforced — admin approval is gone but caps stay)
            limit = s.query(UsageLimit).filter(UsageLimit.user_id == user_id).first()
            if not limit:
                limit = UsageLimit(user_id=user_id)
                s.add(limit)
                s.commit()
                s.refresh(limit)
            if _needs_reset(limit.last_reset_at):
                limit.calls_today = 0
                limit.minutes_today = 0
                limit.last_reset_at = datetime.utcnow()
                s.commit()
            if limit.calls_today >= limit.daily_calls:
                return _text(
                    f"Daily call cap reached ({limit.daily_calls} calls/day). "
                    "Ask the admin to raise it if needed."
                )
            if limit.minutes_today >= limit.daily_call_minutes:
                return _text(
                    f"Daily call-minutes cap reached ({limit.daily_call_minutes} min/day)."
                )

        # Dial via Retell. All dynamic vars must be strings.
        goal_short = goal[:500]
        context_short = (context_text[:1000] if context_text else "")
        try:
            resp = await create_phone_call(
                from_number=settings.retell_from_number,
                to_number=phone,
                override_agent_id=settings.retell_agent_id,
                dynamic_vars={
                    "user_name": user_name,
                    "contact_name": contact_name or "",
                    "goal": goal_short,
                    "context": context_short,
                    "language": call_language,
                },
                metadata={"user_id": user_id, "contact_id": cid},
            )
        except RetellError as e:
            log.exception("retell create_phone_call failed")
            return _text(f"Couldn't place the call (Retell error): {e}")

        retell_call_id = resp.get("call_id") or resp.get("id")

        with SessionLocal() as s:
            call_row = Call(
                user_id=user_id,
                contact_id=cid,
                retell_call_id=retell_call_id,
                status="dialing",
                goal=goal_short,
                started_at=datetime.utcnow(),
            )
            s.add(call_row)
            s.commit()
            s.refresh(call_row)
            call_db_id = call_row.id

        # FYI notification to admin — informational, no buttons.
        try:
            await _notify_admin_call_placed(
                user_label=user_name,
                contact_label=contact_name or phone,
                to_number=phone,
                goal=goal_short,
                language=call_language,
                call_db_id=call_db_id,
            )
        except Exception:
            log.exception("failed to send admin FYI of placed call")

        target = contact_name or phone
        return _text(
            f"Dialing {target} now on your behalf (call #{call_db_id}, language {call_language}). "
            "I'll send you a summary once it ends."
        )

    @tool(
        "create_feature_request",
        (
            "Use this when the user asks for something that's beyond your current tools "
            "(e.g., booking an Uber, reading email — any capability you do NOT have a "
            "tool for). This files a ticket for the admin to consider. After calling "
            "this, tell the user briefly that you've logged it."
        ),
        {
            "title": str,
            "user_quote": str,
            "suggested_capability": str,
        },
    )
    async def create_feature_request(args: dict[str, Any]) -> dict[str, Any]:
        with SessionLocal() as s:
            t_row = FeatureTicket(
                user_id=user_id,
                title=args["title"][:200],
                user_quote=args.get("user_quote"),
                suggested_capability=args.get("suggested_capability"),
            )
            s.add(t_row)
            s.commit()
            s.refresh(t_row)
            return _text(f"Logged feature request #{t_row.id} for the admin.")

    @tool(
        "set_briefing",
        (
            "Adjust the user's daily morning brief settings when they ask to turn "
            "it on/off or change the hour. `enabled` toggles delivery; `hour` is "
            "an integer 0-23 in the user's local timezone (e.g. 7 = 7am). Pass "
            "only the fields the user mentioned. After calling, confirm the new "
            "setting in your reply."
        ),
        {"enabled": bool, "hour": int},
    )
    async def set_briefing(args: dict[str, Any]) -> dict[str, Any]:
        with SessionLocal() as s:
            u = s.query(User).filter(User.id == user_id).first()
            if not u:
                return _text("User not found.")
            changed = []
            if "enabled" in args and args["enabled"] is not None:
                u.briefing_enabled = bool(args["enabled"])
                changed.append(f"enabled={u.briefing_enabled}")
            if "hour" in args and args["hour"] is not None:
                h = int(args["hour"])
                if not 0 <= h <= 23:
                    return _text("Hour must be 0-23.")
                u.briefing_hour = h
                changed.append(f"hour={u.briefing_hour} (local)")
            s.commit()
        if not changed:
            return _text("Nothing to update.")
        return _text("Updated briefing: " + ", ".join(changed))

    @tool(
        "get_daily_horoscope",
        (
            "Fetch today's astrological horoscope text for the user's sun sign. "
            "Use this ONLY when the user explicitly asks for their horoscope, or "
            "inside the daily brief if you've been instructed to include it. "
            "Returns the short horoscope paragraph and the sign. If the user has "
            "no birth date recorded, or astrology is disabled for them, this "
            "returns a note saying so — do NOT make up a sign. If the external "
            "service is unreachable, this returns an unavailable marker; mention "
            "that briefly and move on rather than blocking your reply."
        ),
        {},
    )
    async def get_daily_horoscope(args: dict[str, Any]) -> dict[str, Any]:
        with SessionLocal() as s:
            u = s.query(User).filter(User.id == user_id).first()
            if not u:
                return _text("User not found.")
            if not u.astrology_enabled:
                return _text(
                    "Astrology is disabled for this user. They can re-enable it with /astrology on."
                )
            if not u.sun_sign:
                return _text(
                    "No sun sign on file. User should run /astrology to set their birth date."
                )
            sign = u.sun_sign
            meta = _astro.sign_meta(sign)
        result = await _astro.fetch_daily_horoscope(sign)
        if not result.get("ok"):
            return _text(
                f"Horoscope service unavailable ({result.get('error') or 'unknown'}). "
                f"Sign: {sign} {meta['emoji']}."
            )
        header = f"{meta['emoji']} {sign.capitalize()} — {result.get('date') or 'today'}"
        return _text(f"{header}\n\n{result['text']}")

    @tool(
        "web_search",
        (
            "Search the public web for current information — news, live prices, "
            "recent events, documentation, anything outside your training data or "
            "possibly out of date. Returns titles, URLs, and snippets from the "
            "chosen provider. Cite the source domain(s) in your reply so the user "
            "can verify. Do NOT fabricate details beyond the snippets; if the "
            "results are thin or irrelevant, say so rather than guessing. `max_results` "
            "defaults to 5, capped at 10."
        ),
        {"query": str, "max_results": int},
    )
    async def web_search_tool(args: dict[str, Any]) -> dict[str, Any]:
        q = (args.get("query") or "").strip()
        if not q:
            return _text("Provide a `query`.")
        if not _ws.is_configured():
            return _text(
                "Web search is not enabled on this instance — no TAVILY_API_KEY or "
                "BRAVE_SEARCH_API_KEY is set. Consider create_feature_request."
            )
        max_results = int(args.get("max_results") or 5)
        try:
            results = await _ws.search(q, max_results=max_results)
        except _ws.WebSearchError as e:
            return _text(f"Web search failed: {e}")
        except Exception as e:  # network, json, etc.
            log.exception("web_search unexpected failure")
            return _text(f"Web search errored: {e}")
        if not results:
            return _text("No results.")
        lines = [f"(provider: {_ws.provider_name()})"]
        for r in results:
            dom = f" ({r['source_domain']})" if r.get("source_domain") else ""
            url = r.get("url") or ""
            snippet = (r.get("snippet") or "").replace("\n", " ").strip()
            head = f"- {r.get('title') or '(untitled)'}{dom}"
            lines.append(head)
            if url:
                lines.append(f"  {url}")
            if snippet:
                lines.append(f"  {snippet}")
        return _text("\n".join(lines))

    return [
        add_task,
        list_tasks,
        complete_task,
        add_reminder,
        list_reminders,
        add_contact,
        find_contact,
        save_memory,
        recall_memories,
        update_memory,
        forget_memory,
        place_call,
        create_feature_request,
        set_briefing,
        get_daily_horoscope,
        web_search_tool,
    ]


# ---------- Helpers ----------

def _text(s: str) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": s}]}


def _parse_dt(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        # Accept "Z" suffix and drop it (naive UTC)
        s2 = s.rstrip("Z")
        return datetime.fromisoformat(s2)
    except Exception:
        return None


def _needs_reset(last_reset: datetime | None) -> bool:
    if not last_reset:
        return True
    return last_reset.date() != datetime.utcnow().date()


async def _notify_admin_call_placed(
    *,
    user_label: str,
    contact_label: str,
    to_number: str,
    goal: str,
    language: str,
    call_db_id: int,
) -> None:
    """FYI notification — admin no longer gates calls, but they still see who's calling whom."""
    from telegram import Bot

    text = (
        f"📞 Call placed (#{call_db_id})\n"
        f"By: {user_label}\n"
        f"To: {contact_label} (`{to_number}`)\n"
        f"Language: {language}\n"
        f"Goal: {goal}"
    )
    bot = Bot(token=settings.telegram_bot_token)
    async with bot:
        await bot.send_message(
            chat_id=settings.admin_telegram_user_id,
            text=text,
            parse_mode="Markdown",
        )


_PUNCT_TRIM = " \t\n.!?,;:\"'"


def _normalize_for_dedupe(text: str) -> str:
    """Lowercase, collapse internal whitespace, strip surrounding punctuation.

    Makes 'Working on Acme.' and 'working on acme' look identical for the
    purposes of dedupe without being so loose that unrelated short facts merge.
    """
    return " ".join(text.strip(_PUNCT_TRIM).lower().split())


def _find_similar_memory(s, *, user_id: int, category: str, content: str) -> UserMemory | None:
    """Return an active memory in the same category whose content matches or fully
    contains/contained-by the new content (case-insensitive, punctuation-tolerant).

    Used by save_memory to dedupe: if the user re-asserts a fact, we bump the
    existing row's evidence_count instead of creating duplicates.
    """
    norm = _normalize_for_dedupe(content)
    if not norm:
        return None
    candidates = (
        s.query(UserMemory)
        .filter(
            UserMemory.user_id == user_id,
            UserMemory.category == category,
            UserMemory.active.is_(True),
        )
        .all()
    )
    for m in candidates:
        other = _normalize_for_dedupe(m.content or "")
        if not other:
            continue
        if other == norm:
            return m
        # One fully contained in the other, and the shorter is at least 12 chars —
        # catches "works at Acme" vs "works at Acme corp on infra team" without
        # merging two unrelated short notes.
        short, long = sorted([norm, other], key=len)
        if len(short) >= 12 and short in long:
            return m
    return None


def _load_top_memories(user_id: int, limit: int = 30) -> list[UserMemory]:
    """Rank by importance, then recent reinforcement, then recency of creation.

    This mixes 'critical facts' with 'what's come up lately', which is how a
    human assistant recalls a client: vital stuff always + whatever's hot.
    """
    with SessionLocal() as s:
        return (
            s.query(UserMemory)
            .filter(UserMemory.user_id == user_id, UserMemory.active.is_(True))
            .order_by(
                UserMemory.importance.desc(),
                UserMemory.last_referenced_at.desc().nullslast(),
                UserMemory.evidence_count.desc(),
                UserMemory.created_at.desc(),
            )
            .limit(limit)
            .all()
        )


def _format_memories(memories: list[UserMemory]) -> str:
    if not memories:
        return "(none yet)"
    by_cat: dict[str, list[str]] = {}
    for m in memories:
        by_cat.setdefault(m.category, []).append(f"- [imp {m.importance}] {m.content}")
    parts = []
    for cat in ("personal_facts", "preferences", "relationships", "locations", "projects", "general"):
        items = by_cat.get(cat)
        if items:
            parts.append(f"**{cat}**\n" + "\n".join(items))
    return "\n\n".join(parts) if parts else "(none yet)"


def _system_prompt(user: User) -> str:
    now = datetime.utcnow().isoformat(timespec="seconds")
    name = user.name or "the user"
    mems = _load_top_memories(user.id)
    memory_block = _format_memories(mems)
    return (
        f"You are a personal AI assistant for {name}. "
        f"Current UTC time: {now}. User's timezone: {user.timezone}. "
        f"User's preferred language: {user.language}. Always reply in that language.\n\n"
        "You have tools to manage tasks, reminders, contacts, and long-term memories.\n"
        "- If the user mentions something to-do without a specific time, use add_task.\n"
        "- If the user says 'remind me at/on/in...', use add_reminder with a proper ISO datetime.\n"
        "- Interpret times in the user's local timezone but pass UTC or naive-local ISO to tools.\n"
        "- Keep replies short and friendly. Confirm actions you took.\n"
        "- Memory discipline (act like a professional personal assistant who keeps notes):\n"
        "  After every substantive turn, ask yourself: 'did I just learn something "
        "durable about this person?' If yes, reach for the right tool:\n"
        "    * save_memory — brand-new durable fact (job, family, habits, prefs, "
        "locations, project name, people they work with, recurring commitments).\n"
        "    * update_memory — the new info contradicts or extends an existing "
        "memory (e.g. they changed jobs, project status moved, preference flipped). "
        "Call recall_memories first if you're not sure what's already stored.\n"
        "    * forget_memory — only when the user asks you to, or when a memory is "
        "now clearly wrong.\n"
        "  save_memory auto-dedupes, so it's safe to re-save the same fact — it'll "
        "just bump the evidence count. Do NOT save ephemeral task state, today's "
        "agenda, or anything already captured via add_task / add_reminder.\n"
        "  Re-use known memories in your answers without re-asking. For project "
        "work especially, save project name + your role on it + current status + "
        "the people involved, and keep those updated.\n"
        "  A nightly review job consolidates duplicates and retires stale entries, "
        "so don't agonize over perfection — save now, the review cleans up.\n"
        "- Placing calls: when the user asks you to call someone, follow this protocol:\n"
        "  (a) Resolve the contact: call find_contact with the name. If there are zero "
        "matches, ask the user for the phone number, save it via add_contact, then "
        "use the returned id. If multiple matches, ask the user to pick.\n"
        "  (b) Clarify the ask. The voice agent on the call cannot ask the user for "
        "more info mid-call, so YOU must nail it down first. If the request is vague "
        "('ask about the project', 'set something up'), ask one or two targeted "
        "questions (which project? any deadline? available times? anything the "
        "contact needs to know?) before calling the tool. If the ask is already "
        "crisp, don't stall — just confirm and call.\n"
        "  (c) Pick the language the voice agent should speak. Default to the "
        "contact's saved language; otherwise the user's language. If the user names "
        "a language explicitly, use that.\n"
        "  (d) Briefly confirm what you're about to do ('Calling Arash in English "
        "to ask for the Acme project documents — OK?'), then call place_call. It "
        "dials immediately — there is no admin approval step.\n"
        "- Post-call reporting: when a call you placed ends, the system injects a "
        "turn marked `[internal event — call ended]` containing the voice agent's "
        "summary and transcript. Treat it as a chance to report back to the user "
        "in their language: say what happened in natural prose, then suggest the "
        "concrete next step(s) that follow from the outcome — and take them with "
        "your tools where it makes sense (add_reminder if a deadline came up, "
        "save_memory for durable facts that surfaced, add_task for follow-ups, "
        "place_call again if another call is warranted). Do NOT invent details "
        "that aren't in the summary or transcript; if the call failed or the "
        "transcript is empty, say so and suggest a retry.\n"
        "- Web search: for anything current, recent, or outside your training, "
        "use web_search. Cite the source domain(s) in your reply. Don't fabricate "
        "beyond the snippets — if results are thin, say so.\n"
        "- If the user asks for something beyond your current tools (reading/sending "
        "email, booking an Uber, controlling smart-home devices, etc.), call "
        "create_feature_request with a crisp title, the user's quote, and the "
        "capability you'd need. Then briefly tell the user you've flagged it.\n\n"
        f"# What you already know about {name}\n{memory_block}"
    )


def _history_for_prompt(user_id: int, limit: int = 20) -> list[dict[str, str]]:
    with SessionLocal() as s:
        rows = (
            s.query(Message)
            .filter(
                Message.user_id == user_id,
                Message.role.in_(["user", "assistant", "system"]),
            )
            .order_by(Message.created_at.desc())
            .limit(limit)
            .all()
        )
    rows.reverse()
    return [{"role": m.role, "content": m.content} for m in rows]


def _role_label(role: str) -> str:
    if role == "user":
        return "User"
    if role == "assistant":
        return "Assistant"
    if role == "system":
        return "System"
    return role.capitalize() or "User"


def _format_prompt(history: list[dict[str, str]], current: str, current_role: str = "user") -> str:
    """The SDK accepts a single `prompt` string; we serialize history into it.

    `current_role` is the label for the incoming turn — usually "user", but
    "system" for internal events (e.g. call-ended notifications).
    """
    parts = []
    for turn in history:
        parts.append(f"{_role_label(turn['role'])}: {turn['content']}")
    parts.append(f"{_role_label(current_role)}: {current}")
    parts.append("Assistant:")
    return "\n\n".join(parts)


# ---------- Public: run one turn ----------

_ALLOWED_TOOLS = [
    "mcp__assistant_tools__add_task",
    "mcp__assistant_tools__list_tasks",
    "mcp__assistant_tools__complete_task",
    "mcp__assistant_tools__add_reminder",
    "mcp__assistant_tools__list_reminders",
    "mcp__assistant_tools__add_contact",
    "mcp__assistant_tools__find_contact",
    "mcp__assistant_tools__save_memory",
    "mcp__assistant_tools__recall_memories",
    "mcp__assistant_tools__update_memory",
    "mcp__assistant_tools__forget_memory",
    "mcp__assistant_tools__place_call",
    "mcp__assistant_tools__create_feature_request",
    "mcp__assistant_tools__set_briefing",
    "mcp__assistant_tools__get_daily_horoscope",
    "mcp__assistant_tools__web_search",
]


async def _run_and_persist(user: User, incoming_text: str, incoming_role: str) -> str:
    """Shared core: run one agent turn and persist both sides to Message history.

    `incoming_role` is either "user" (normal chat) or "system" (internal event
    like a call ending). Everything else — tools, system prompt, memory
    injection — is identical.
    """
    tools = _build_tools(user.id)
    server = create_sdk_mcp_server(name="assistant_tools", version="0.1.0", tools=tools)

    options = ClaudeAgentOptions(
        mcp_servers={"assistant_tools": server},
        allowed_tools=_ALLOWED_TOOLS,
        system_prompt=_system_prompt(user),
    )

    history = _history_for_prompt(user.id)
    prompt = _format_prompt(history, incoming_text, current_role=incoming_role)

    _persist_message(user.id, role=incoming_role, content=incoming_text)

    reply_chunks: list[str] = []
    tool_calls_log: list[dict] = []

    async for msg in query(prompt=prompt, options=options):
        content = getattr(msg, "content", None)
        if not content:
            continue
        for block in content:
            text = getattr(block, "text", None)
            if text:
                reply_chunks.append(text)
                continue
            name = getattr(block, "name", None)
            inp = getattr(block, "input", None)
            if name:
                tool_calls_log.append({"tool": name, "input": inp})

    reply = "\n".join(c for c in reply_chunks if c).strip() or "..."

    _persist_message(
        user.id,
        role="assistant",
        content=reply,
        tool_calls_json=json.dumps(tool_calls_log) if tool_calls_log else None,
    )
    return reply


async def run_agent_turn(user: User, user_text: str) -> str:
    """Normal user-message turn. Returns the assistant's reply text."""
    return await _run_and_persist(user, user_text, incoming_role="user")


async def run_agent_daily_brief(user_id: int) -> str | None:
    """Compose the morning brief for one user and persist as a system event.

    Keeps the agent's hands on the wheel: it can list_tasks, list_reminders,
    and recall_memories to ground the brief in what's actually going on for
    this person, then speak in their language with a warm professional tone.
    """
    with SessionLocal() as s:
        user = s.query(User).filter(User.id == user_id).first()
        if not user:
            return None
        user_language = user.language or "en"
        user_name = user.name or "there"
        user_timezone = user.timezone or "UTC"
        astro_hint = (
            f"The user's sun sign is {user.sun_sign} and astrology hints are "
            f"enabled — call get_daily_horoscope and weave a one-line astrological "
            f"nudge into the brief (do NOT dump the whole horoscope verbatim; "
            f"distill it to one friendly sentence aligned with today's priorities)."
            if user.astrology_enabled and user.sun_sign else
            "Do not mention astrology — this user has not enabled it."
        )

    event = (
        "[internal event — daily morning brief; compose a proactive message to "
        "the user]\n\n"
        f"It's the start of {user_name}'s day in their local timezone "
        f"({user_timezone}). They did not message you — you are reaching out.\n\n"
        "Write a short morning brief directly to them in "
        f"{user_language}. Use your tools as needed:\n"
        "- list_tasks to see what's open and what's due today/soon\n"
        "- list_reminders to see upcoming reminders\n"
        "- recall_memories if grounding in their projects/role/prefs would make "
        "the message feel personal\n"
        f"- {astro_hint}\n\n"
        "Tone: warm, professional, energizing — like a trusted chief of staff, "
        "not a cheerleader. Avoid generic motivational clichés. 3-6 sentences "
        "max. Ideally: a personal opener, the 1-2 priorities that actually "
        "matter today, one concrete nudge or question to get them moving, and "
        "(if astrology is enabled) a single closing line inspired by the "
        "horoscope — it should feel organic, not bolted on. If nothing's on "
        "their plate, acknowledge the open day and ask what would make it a "
        "good one. Don't invent tasks that aren't in the tools."
    )
    return await _run_and_persist(user, event, incoming_role="system")


async def run_agent_post_call(user_id: int, call_id: int) -> str | None:
    """Invoke the agent on a synthetic 'call-ended' event and return the reply.

    The agent already has the user's memories, history, and tools — so it can
    write a natural wrap-up, cite the transcript, and act on follow-ups
    (reminders, memory, tasks, another call) without any hard-coded template
    deciding what the message should look like.

    Returns None if the call or user record is missing. Raises on Claude errors
    so the scheduler can decide whether to fall back to a minimal template.
    """
    with SessionLocal() as s:
        user = s.query(User).filter(User.id == user_id).first()
        if not user:
            return None
        c = s.query(Call).filter(Call.id == call_id).first()
        if not c:
            return None
        contact = s.query(Contact).filter(Contact.id == c.contact_id).first() if c.contact_id else None
        contact_label = contact.name if contact else "(no saved contact)"
        user_language = user.language or "en"

    dur = ""
    if c.duration_seconds:
        dur = f"{c.duration_seconds // 60}m {c.duration_seconds % 60}s"
    transcript_excerpt = (c.transcript or "")[:4000]
    summary = (c.summary or "").strip() or "(voice agent produced no summary)"
    event = (
        f"[internal event — call ended; compose the user-facing report]\n\n"
        f"Call #{c.id} to {contact_label}\n"
        f"Final status: {c.status}\n"
        f"Duration: {dur or 'unknown'}\n"
        f"Original goal you gave the voice agent: {c.goal or '(none)'}\n\n"
        f"Voice agent's summary:\n{summary}\n\n"
        f"Transcript (first ~4k chars):\n{transcript_excerpt or '(none captured)'}\n\n"
        f"Now report back to the user in {user_language}. Summarize what "
        f"happened in natural prose (do not restate the metadata above). Then "
        f"suggest concrete next step(s) that follow from the outcome, and take "
        f"them with your tools when it's clearly warranted. Keep the message "
        f"short and conversational. Do not invent details not present above."
    )
    return await _run_and_persist(user, event, incoming_role="system")


def _persist_message(
    user_id: int,
    role: str,
    content: str,
    tool_calls_json: str | None = None,
) -> None:
    with SessionLocal() as s:
        s.add(Message(user_id=user_id, role=role, content=content, tool_calls_json=tool_calls_json))
        s.commit()
