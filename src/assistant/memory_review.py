"""Nightly memory-review job.

For each user with recent conversation activity, ask Claude to look across
their active memories + recent messages and return a structured diff:

    - auto_applied: safe ops (dedup merges, evidence bumps, brand-new memories)
    - pending_approval: risky ops (retire, rewrite, importance changes on
      high-importance items) — queued as MemoryReviewItem rows for the admin.

The job writes one MemoryReview audit row per run per user, and one
MemoryReviewItem per pending suggestion. Admins approve/reject on the
dashboard; the agent's own tools never touch the review queue directly.

Why a review job at all: save_memory is additive, so over weeks you get
duplicates, stale project status, contradictions. A nightly consolidation
keeps the system-prompt memory block sharp without asking the user to curate.
"""
from __future__ import annotations

import json
import logging
import os
import re
from datetime import datetime, timedelta
from typing import Any

from assistant.config import settings
from assistant.db import (
    MemoryReview,
    MemoryReviewItem,
    Message,
    SessionLocal,
    User,
    UserMemory,
)

log = logging.getLogger(__name__)


# Only run if the user has had at least this many user-role messages since
# the previous review. Keeps cost down on quiet users.
MIN_NEW_MESSAGES = 5
# How far back to pull messages for the review prompt.
MESSAGES_LOOKBACK_DAYS = 14
MESSAGES_LIMIT = 120
# Never auto-change importance on memories at this importance or above —
# those changes go to the admin review queue.
HIGH_IMPORTANCE_THRESHOLD = 4


# ---------- Public entry points ----------

async def run_memory_review_for_all_users() -> dict[str, int]:
    """Iterate over users who have been active recently and run a review for each.

    Returns counts: {users_scanned, users_reviewed, items_auto, items_pending, errors}.
    """
    if not settings.anthropic_api_key and not os.environ.get("ANTHROPIC_API_KEY"):
        log.info("memory review skipped: no ANTHROPIC_API_KEY")
        return {"users_scanned": 0, "users_reviewed": 0, "items_auto": 0, "items_pending": 0, "errors": 0}

    stats = {"users_scanned": 0, "users_reviewed": 0, "items_auto": 0, "items_pending": 0, "errors": 0}
    with SessionLocal() as s:
        users = s.query(User).filter(User.status == "approved").all()
        candidates = []
        for u in users:
            stats["users_scanned"] += 1
            last_review = (
                s.query(MemoryReview)
                .filter(MemoryReview.user_id == u.id)
                .order_by(MemoryReview.ran_at.desc())
                .first()
            )
            since = last_review.ran_at if last_review else datetime.utcnow() - timedelta(days=MESSAGES_LOOKBACK_DAYS)
            new_msgs = (
                s.query(Message)
                .filter(
                    Message.user_id == u.id,
                    Message.role == "user",
                    Message.created_at > since,
                )
                .count()
            )
            if new_msgs >= MIN_NEW_MESSAGES:
                candidates.append(u.id)

    for uid in candidates:
        try:
            result = await run_memory_review_for_user(uid)
            stats["users_reviewed"] += 1
            stats["items_auto"] += result.get("auto_applied_count", 0)
            stats["items_pending"] += result.get("pending_count", 0)
        except Exception:
            log.exception("memory review failed for user %s", uid)
            stats["errors"] += 1
    return stats


async def run_memory_review_for_user(user_id: int) -> dict[str, Any]:
    """Run one memory review for one user. Always writes a MemoryReview audit row
    (with status='ok' or 'error'), even if nothing changed.
    """
    with SessionLocal() as s:
        user = s.query(User).filter(User.id == user_id).first()
        if not user:
            raise ValueError(f"user {user_id} not found")

        memories = (
            s.query(UserMemory)
            .filter(UserMemory.user_id == user_id, UserMemory.active.is_(True))
            .order_by(UserMemory.importance.desc(), UserMemory.created_at.asc())
            .all()
        )
        memories_before = len(memories)
        memory_snapshot = [
            {
                "id": m.id,
                "category": m.category,
                "content": m.content,
                "importance": m.importance,
                "evidence_count": m.evidence_count or 1,
                "last_referenced_at": m.last_referenced_at.isoformat() if m.last_referenced_at else None,
                "created_at": m.created_at.isoformat() if m.created_at else None,
            }
            for m in memories
        ]

        cutoff = datetime.utcnow() - timedelta(days=MESSAGES_LOOKBACK_DAYS)
        msg_rows = (
            s.query(Message)
            .filter(
                Message.user_id == user_id,
                Message.role.in_(["user", "assistant"]),
                Message.created_at > cutoff,
            )
            .order_by(Message.created_at.asc())
            .limit(MESSAGES_LIMIT)
            .all()
        )
        messages_scanned = len(msg_rows)
        transcript = "\n".join(
            f"{m.role}: {(m.content or '').strip()[:500]}" for m in msg_rows if (m.content or "").strip()
        )

    # Seed the audit row early so even errors are logged.
    with SessionLocal() as s:
        review = MemoryReview(
            user_id=user_id,
            messages_scanned=messages_scanned,
            memories_before=memories_before,
            memories_after=memories_before,
            status="ok",
        )
        s.add(review)
        s.commit()
        s.refresh(review)
        review_id = review.id

    try:
        diff = await _ask_claude_for_diff(
            user_name=user.name or "the user",
            memory_snapshot=memory_snapshot,
            transcript=transcript,
        )
    except Exception as e:
        log.exception("claude diff failed for user %s", user_id)
        with SessionLocal() as s:
            r = s.query(MemoryReview).filter(MemoryReview.id == review_id).first()
            if r:
                r.status = "error"
                r.error = str(e)[:500]
                s.commit()
        return {"auto_applied_count": 0, "pending_count": 0, "error": str(e)}

    auto_applied, pending = _apply_diff(user_id=user_id, review_id=review_id, diff=diff)

    with SessionLocal() as s:
        memories_after = (
            s.query(UserMemory)
            .filter(UserMemory.user_id == user_id, UserMemory.active.is_(True))
            .count()
        )
        r = s.query(MemoryReview).filter(MemoryReview.id == review_id).first()
        if r:
            r.memories_after = memories_after
            r.auto_applied_json = json.dumps(auto_applied)
            r.pending_json = json.dumps(pending)
            s.commit()

    return {
        "auto_applied_count": sum(len(v) for v in auto_applied.values()),
        "pending_count": len(pending),
    }


# ---------- LLM diff prompt ----------

_SYSTEM_PROMPT = """You are a memory-consolidation assistant inside a personal-assistant system. \
You receive a snapshot of stored long-term memories about a user plus the last two weeks of their \
conversation with the assistant. Your job is to produce a JSON diff that keeps the memory store \
relevant, non-duplicative, and current.

You NEVER get to execute changes directly. You return a single JSON object that the system parses. \
Safe changes are auto-applied; destructive or high-impact changes are queued for admin review.

Categories in use: personal_facts, preferences, relationships, locations, projects, general.

Output ONLY a single valid JSON object in this exact shape (no prose before or after, no markdown fences):

{
  "analysis": "one short paragraph, max 400 chars, on what changed and why",
  "auto_applied": {
    "merges": [{"keep_id": 7, "retire_id": 12, "new_content": "consolidated text", "reason": "..."}],
    "evidence_bumps": [{"memory_id": 4, "reason": "user confirmed this twice this week"}],
    "new_memories": [{"category": "projects", "content": "Acme migration kickoff 2026-04-20", "importance": 3, "reason": "..."}]
  },
  "pending_approval": {
    "retire": [{"memory_id": 9, "reason": "user no longer at that company"}],
    "rewrite": [{"memory_id": 3, "new_content": "...", "reason": "..."}],
    "demote": [{"memory_id": 2, "new_importance": 2, "reason": "..."}],
    "promote": [{"memory_id": 5, "new_importance": 5, "reason": "..."}]
  }
}

Rules:
- Only reference memory ids that exist in the snapshot.
- merges: retire_id is removed, keep_id stays (optionally rewritten via new_content).
- new_memories: only truly NEW facts from the conversation, not restatements of existing memories.
- Put in pending_approval (not auto_applied) any destructive change (retire, rewrite) or any \
importance change on a memory currently at importance 4 or 5.
- If nothing needs to change, return the shape above with empty arrays.
- Be conservative: when unsure, do nothing rather than guessing.
"""


async def _ask_claude_for_diff(
    *,
    user_name: str,
    memory_snapshot: list[dict],
    transcript: str,
) -> dict[str, Any]:
    """Call Claude via the Agent SDK with no tools and parse its JSON reply."""
    # Import inside the function so the module itself doesn't hard-require the SDK
    # (e.g. when running the migration init_db on a fresh box).
    from claude_agent_sdk import ClaudeAgentOptions, query  # noqa: E402

    if settings.anthropic_api_key:
        os.environ.setdefault("ANTHROPIC_API_KEY", settings.anthropic_api_key)

    user_prompt = (
        f"User name: {user_name}\n\n"
        f"=== Current active memories (JSON) ===\n{json.dumps(memory_snapshot, indent=2)}\n\n"
        f"=== Recent conversation (last {MESSAGES_LOOKBACK_DAYS} days, oldest first) ===\n"
        f"{transcript or '(no recent messages)'}\n\n"
        "Produce the JSON diff now."
    )
    options = ClaudeAgentOptions(system_prompt=_SYSTEM_PROMPT, allowed_tools=[])

    chunks: list[str] = []
    async for msg in query(prompt=user_prompt, options=options):
        content = getattr(msg, "content", None)
        if not content:
            continue
        for block in content:
            text = getattr(block, "text", None)
            if text:
                chunks.append(text)
    raw = "\n".join(chunks).strip()
    return _parse_diff_json(raw)


def _parse_diff_json(raw: str) -> dict[str, Any]:
    """Extract a JSON object from Claude's response, even if wrapped in fences."""
    if not raw:
        raise ValueError("empty response from Claude")
    # Strip markdown fences if any.
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", raw, re.DOTALL)
    candidate = fenced.group(1) if fenced else raw
    # If there's leading prose, find the first { and the matching last }.
    start = candidate.find("{")
    end = candidate.rfind("}")
    if start == -1 or end == -1 or end < start:
        raise ValueError(f"no JSON object in response: {raw[:200]}")
    payload = candidate[start:end + 1]
    return json.loads(payload)


# ---------- Apply the diff ----------

def _apply_diff(
    *,
    user_id: int,
    review_id: int,
    diff: dict[str, Any],
) -> tuple[dict[str, list], list[dict]]:
    """Apply safe ops, queue risky ops. Returns (auto_applied_record, pending_record).

    Both return values are used to populate the MemoryReview audit row.
    """
    auto = diff.get("auto_applied") or {}
    pending = diff.get("pending_approval") or {}

    auto_record: dict[str, list] = {"merges": [], "evidence_bumps": [], "new_memories": []}
    pending_record: list[dict] = []

    valid_categories = {
        "personal_facts", "preferences", "relationships", "locations", "projects", "general"
    }

    with SessionLocal() as s:
        # Helper: is this memory id actually owned by this user and active?
        def _owned(mid: int) -> UserMemory | None:
            return (
                s.query(UserMemory)
                .filter(UserMemory.id == mid, UserMemory.user_id == user_id, UserMemory.active.is_(True))
                .first()
            )

        # --- merges: retire one, optionally rewrite the other ---
        for m in auto.get("merges", []) or []:
            keep_id = m.get("keep_id")
            retire_id = m.get("retire_id")
            if not isinstance(keep_id, int) or not isinstance(retire_id, int) or keep_id == retire_id:
                continue
            keep = _owned(keep_id)
            retire = _owned(retire_id)
            if not keep or not retire:
                continue
            # Guardrail: never retire a high-importance memory via auto-merge.
            if (retire.importance or 1) >= HIGH_IMPORTANCE_THRESHOLD:
                pending_record.append({
                    "action": "retire",
                    "target_memory_id": retire.id,
                    "proposal": {"reason": m.get("reason") or "merge candidate"},
                })
                continue
            now = datetime.utcnow()
            retire.active = False
            retire.updated_at = now
            if m.get("new_content"):
                keep.content = str(m["new_content"])[:2000]
            keep.evidence_count = (keep.evidence_count or 1) + (retire.evidence_count or 1)
            keep.last_referenced_at = now
            keep.updated_at = now
            s.commit()
            auto_record["merges"].append({
                "keep_id": keep.id,
                "retire_id": retire.id,
                "reason": m.get("reason"),
            })

        # --- evidence_bumps ---
        for b in auto.get("evidence_bumps", []) or []:
            mid = b.get("memory_id")
            if not isinstance(mid, int):
                continue
            mem = _owned(mid)
            if not mem:
                continue
            mem.evidence_count = (mem.evidence_count or 1) + 1
            mem.last_referenced_at = datetime.utcnow()
            s.commit()
            auto_record["evidence_bumps"].append({"memory_id": mid, "reason": b.get("reason")})

        # --- new_memories: add fresh, but dedupe against existing ---
        # Import lazily — tools module uses this helper too.
        from assistant.agent import _find_similar_memory  # noqa: E402
        for n in auto.get("new_memories", []) or []:
            cat = n.get("category") or "general"
            if cat not in valid_categories:
                cat = "general"
            content = (n.get("content") or "").strip()
            if not content:
                continue
            importance = n.get("importance")
            try:
                importance = max(1, min(5, int(importance))) if importance is not None else 2
            except Exception:
                importance = 2
            existing = _find_similar_memory(s, user_id=user_id, category=cat, content=content)
            if existing:
                existing.evidence_count = (existing.evidence_count or 1) + 1
                existing.last_referenced_at = datetime.utcnow()
                s.commit()
                auto_record["evidence_bumps"].append(
                    {"memory_id": existing.id, "reason": "duplicate of proposed new memory"}
                )
                continue
            mem = UserMemory(
                user_id=user_id,
                category=cat,
                content=content[:2000],
                importance=importance,
                source="consolidated",
                last_referenced_at=datetime.utcnow(),
            )
            s.add(mem)
            s.commit()
            s.refresh(mem)
            auto_record["new_memories"].append({
                "memory_id": mem.id, "category": cat, "content": content[:200],
            })

        # --- pending_approval: queue as MemoryReviewItem rows ---
        for action_key in ("retire", "rewrite", "demote", "promote"):
            for item in pending.get(action_key, []) or []:
                mid = item.get("memory_id")
                if not isinstance(mid, int):
                    continue
                mem = _owned(mid)
                if not mem:
                    continue
                proposal = dict(item)
                proposal.pop("reason", None)
                reason = item.get("reason")
                pending_record.append({
                    "action": action_key,
                    "target_memory_id": mid,
                    "proposal": proposal,
                    "reason": reason,
                })

        # Collapse prior duplicate auto-merge rejections into the queue too.
        for entry in pending_record:
            s.add(MemoryReviewItem(
                review_id=review_id,
                user_id=user_id,
                action=entry["action"],
                target_memory_id=entry.get("target_memory_id"),
                proposal_json=json.dumps(entry.get("proposal", {})),
                reason=entry.get("reason"),
                status="pending",
            ))
        s.commit()

    return auto_record, pending_record


# ---------- Admin-side: apply/reject a pending item ----------

def resolve_review_item(item_id: int, *, decision: str, admin_id: int | None = None) -> tuple[bool, str]:
    """Approve (apply) or reject a queued review item. Called from the dashboard."""
    assert decision in {"approve", "reject"}, "decision must be approve or reject"
    with SessionLocal() as s:
        item = s.query(MemoryReviewItem).filter(MemoryReviewItem.id == item_id).first()
        if not item:
            return False, f"Item #{item_id} not found."
        if item.status != "pending":
            return False, f"Item #{item_id} already {item.status}."

        if decision == "reject":
            item.status = "rejected"
            item.resolved_at = datetime.utcnow()
            item.resolved_by_admin_id = admin_id
            s.commit()
            return True, f"Rejected item #{item_id}."

        # Apply.
        mem = None
        if item.target_memory_id:
            mem = s.query(UserMemory).filter(UserMemory.id == item.target_memory_id).first()
        try:
            proposal = json.loads(item.proposal_json or "{}")
        except Exception:
            proposal = {}

        action = item.action
        if action == "retire" and mem:
            mem.active = False
            mem.updated_at = datetime.utcnow()
        elif action == "rewrite" and mem:
            new_content = proposal.get("new_content")
            if new_content:
                mem.content = str(new_content)[:2000]
                mem.updated_at = datetime.utcnow()
        elif action in ("demote", "promote") and mem:
            new_imp = proposal.get("new_importance")
            try:
                new_imp = max(1, min(5, int(new_imp)))
            except Exception:
                return False, "Invalid new_importance in proposal."
            mem.importance = new_imp
            mem.updated_at = datetime.utcnow()
        else:
            return False, f"Cannot apply action {action!r} (memory missing?)."

        item.status = "applied"
        item.resolved_at = datetime.utcnow()
        item.resolved_by_admin_id = admin_id
        s.commit()
        return True, f"Applied item #{item_id} ({action})."
