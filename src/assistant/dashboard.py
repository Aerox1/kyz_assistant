"""FastAPI admin dashboard. Localhost-only, password-gated.

Pages:
- /login, /logout
- /               — home (stats)
- /users          — list users
- /users/{id}     — detail (profile, tasks, messages, approve/block/unblock)
- /tickets        — feature-ticket queue (skeleton for Phase 2)
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import bcrypt
from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from assistant.config import settings
from assistant.db import (
    Admin,
    Approval,
    Call,
    Contact,
    FeatureTicket,
    MemoryReview,
    MemoryReviewItem,
    Message,
    RequestLog,
    SessionLocal,
    Task,
    User,
    UserMemory,
    engine,
)
from assistant.memory_review import resolve_review_item, run_memory_review_for_user

TEMPLATES_DIR = Path(__file__).parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


def _is_logged_in(request: Request) -> bool:
    return bool(request.session.get("admin_id"))


def _require_admin(request: Request):
    if not _is_logged_in(request):
        raise HTTPException(status_code=401)


def build_app() -> FastAPI:
    app = FastAPI(title="Assistant Admin")
    app.add_middleware(SessionMiddleware, secret_key=settings.session_secret, https_only=False)

    @app.get("/login", response_class=HTMLResponse)
    async def login_page(request: Request):
        return templates.TemplateResponse(request, "login.html", {"error": None})

    @app.post("/login", response_class=HTMLResponse)
    async def login_submit(request: Request, email: str = Form(...), password: str = Form(...)):
        with SessionLocal() as s:
            a = s.query(Admin).filter(Admin.email == email).first()
            ok = bool(a and bcrypt.checkpw(password.encode(), a.password_hash.encode()))
            if not ok:
                return templates.TemplateResponse(
                    request,
                    "login.html",
                    {"error": "Invalid email or password"},
                    status_code=401,
                )
            request.session["admin_id"] = a.id
            request.session["admin_email"] = a.email
            return RedirectResponse("/", status_code=303)

    @app.post("/logout")
    async def logout(request: Request):
        request.session.clear()
        return RedirectResponse("/login", status_code=303)

    @app.get("/", response_class=HTMLResponse)
    async def home(request: Request):
        if not _is_logged_in(request):
            return RedirectResponse("/login", status_code=303)
        with SessionLocal() as s:
            total_users = s.query(User).count()
            pending = s.query(User).filter(User.status == "awaiting_approval").count()
            tasks_open = s.query(Task).filter(Task.status == "open").count()
            tickets_new = s.query(FeatureTicket).filter(FeatureTicket.status == "new").count()
        return templates.TemplateResponse(
            request,
            "home.html",
            {
                "total_users": total_users,
                "pending": pending,
                "tasks_open": tasks_open,
                "tickets_new": tickets_new,
            },
        )

    @app.get("/users", response_class=HTMLResponse)
    async def users_list(request: Request):
        if not _is_logged_in(request):
            return RedirectResponse("/login", status_code=303)
        with SessionLocal() as s:
            users = s.query(User).order_by(User.created_at.desc()).all()
        return templates.TemplateResponse(request, "users.html", {"users": users})

    @app.get("/users/{user_id}", response_class=HTMLResponse)
    async def user_detail(request: Request, user_id: int):
        if not _is_logged_in(request):
            return RedirectResponse("/login", status_code=303)
        with SessionLocal() as s:
            u = s.query(User).filter(User.id == user_id).first()
            if not u:
                raise HTTPException(404)
            tasks = (
                s.query(Task)
                .filter(Task.user_id == user_id)
                .order_by(Task.created_at.desc())
                .limit(50)
                .all()
            )
            messages = (
                s.query(Message)
                .filter(Message.user_id == user_id)
                .order_by(Message.created_at.desc())
                .limit(100)
                .all()
            )
            calls = (
                s.query(Call)
                .filter(Call.user_id == user_id)
                .order_by(Call.created_at.desc())
                .limit(20)
                .all()
            )
        return templates.TemplateResponse(
            request,
            "user_detail.html",
            {"u": u, "tasks": tasks, "messages": messages, "calls": calls},
        )

    @app.post("/users/{user_id}/approve")
    async def approve_user(request: Request, user_id: int):
        _require_admin(request)
        with SessionLocal() as s:
            u = s.query(User).filter(User.id == user_id).first()
            if not u:
                raise HTTPException(404)
            u.status = "approved"
            u.approved_at = datetime.utcnow()
            u.onboarding_step = "done"
            s.commit()
        return RedirectResponse(f"/users/{user_id}", status_code=303)

    @app.post("/users/{user_id}/block")
    async def block_user(request: Request, user_id: int):
        _require_admin(request)
        with SessionLocal() as s:
            u = s.query(User).filter(User.id == user_id).first()
            if not u:
                raise HTTPException(404)
            u.status = "blocked"
            s.commit()
        return RedirectResponse(f"/users/{user_id}", status_code=303)

    @app.post("/users/{user_id}/unblock")
    async def unblock_user(request: Request, user_id: int):
        _require_admin(request)
        with SessionLocal() as s:
            u = s.query(User).filter(User.id == user_id).first()
            if not u:
                raise HTTPException(404)
            u.status = "approved"
            s.commit()
        return RedirectResponse(f"/users/{user_id}", status_code=303)

    @app.get("/users/{user_id}/chat", response_class=HTMLResponse)
    async def user_chat(request: Request, user_id: int, page: int = 1):
        if not _is_logged_in(request):
            return RedirectResponse("/login", status_code=303)
        per_page = 100
        page = max(1, int(page))
        with SessionLocal() as s:
            u = s.query(User).filter(User.id == user_id).first()
            if not u:
                raise HTTPException(404)
            total = s.query(Message).filter(Message.user_id == user_id).count()
            rows = (
                s.query(Message)
                .filter(Message.user_id == user_id)
                .order_by(Message.created_at.desc())
                .offset((page - 1) * per_page)
                .limit(per_page)
                .all()
            )
        rows = list(reversed(rows))
        pages = max(1, (total + per_page - 1) // per_page)
        return templates.TemplateResponse(
            request,
            "user_chat.html",
            {
                "u": u,
                "messages": rows,
                "page": page,
                "pages": pages,
                "total": total,
            },
        )

    @app.get("/users/{user_id}/memories", response_class=HTMLResponse)
    async def user_memories(request: Request, user_id: int):
        if not _is_logged_in(request):
            return RedirectResponse("/login", status_code=303)
        with SessionLocal() as s:
            u = s.query(User).filter(User.id == user_id).first()
            if not u:
                raise HTTPException(404)
            memories = (
                s.query(UserMemory)
                .filter(UserMemory.user_id == user_id)
                .order_by(
                    UserMemory.active.desc(),
                    UserMemory.importance.desc(),
                    UserMemory.last_referenced_at.desc().nullslast(),
                    UserMemory.created_at.desc(),
                )
                .all()
            )
            pending_items = (
                s.query(MemoryReviewItem)
                .filter(MemoryReviewItem.user_id == user_id, MemoryReviewItem.status == "pending")
                .order_by(MemoryReviewItem.created_at.desc())
                .all()
            )
            latest_review = (
                s.query(MemoryReview)
                .filter(MemoryReview.user_id == user_id)
                .order_by(MemoryReview.ran_at.desc())
                .first()
            )
            # Decorate pending items with the current content of the target memory (if any)
            mem_by_id = {m.id: m for m in memories}
            pending_rows = []
            import json as _json
            for it in pending_items:
                try:
                    proposal = _json.loads(it.proposal_json or "{}")
                except Exception:
                    proposal = {}
                pending_rows.append({
                    "item": it,
                    "target": mem_by_id.get(it.target_memory_id) if it.target_memory_id else None,
                    "proposal": proposal,
                })
        return templates.TemplateResponse(
            request,
            "user_memories.html",
            {
                "u": u,
                "memories": memories,
                "pending_rows": pending_rows,
                "latest_review": latest_review,
            },
        )

    @app.post("/users/{user_id}/memories/review-now")
    async def user_memories_review_now(request: Request, user_id: int):
        _require_admin(request)
        with SessionLocal() as s:
            if not s.query(User).filter(User.id == user_id).first():
                raise HTTPException(404)
        try:
            await run_memory_review_for_user(user_id)
        except Exception as e:
            # Surface the error on the page via a flash-style query param
            return RedirectResponse(
                f"/users/{user_id}/memories?err={str(e)[:200]}",
                status_code=303,
            )
        return RedirectResponse(f"/users/{user_id}/memories", status_code=303)

    @app.post("/users/{user_id}/memories/review-items/{item_id}")
    async def user_memories_resolve_item(
        request: Request,
        user_id: int,
        item_id: int,
        decision: str = Form(...),
    ):
        _require_admin(request)
        admin_id = request.session.get("admin_id")
        if decision not in {"approve", "reject"}:
            raise HTTPException(400, "decision must be approve or reject")
        resolve_review_item(item_id, decision=decision, admin_id=admin_id)
        return RedirectResponse(f"/users/{user_id}/memories", status_code=303)

    @app.post("/users/{user_id}/memories")
    async def user_memories_add(
        request: Request,
        user_id: int,
        category: str = Form(...),
        content: str = Form(...),
        importance: int = Form(2),
    ):
        _require_admin(request)
        valid = {"personal_facts", "preferences", "relationships", "locations", "projects", "general"}
        category = category if category in valid else "general"
        importance = max(1, min(5, int(importance)))
        content = (content or "").strip()
        if not content:
            return RedirectResponse(f"/users/{user_id}/memories", status_code=303)
        with SessionLocal() as s:
            if not s.query(User).filter(User.id == user_id).first():
                raise HTTPException(404)
            s.add(UserMemory(
                user_id=user_id,
                category=category,
                content=content[:2000],
                importance=importance,
                source="admin",
            ))
            s.commit()
        return RedirectResponse(f"/users/{user_id}/memories", status_code=303)

    @app.post("/users/{user_id}/memories/{memory_id}")
    async def user_memory_update(
        request: Request,
        user_id: int,
        memory_id: int,
        action: str = Form(...),
        category: str | None = Form(None),
        content: str | None = Form(None),
        importance: int | None = Form(None),
    ):
        _require_admin(request)
        with SessionLocal() as s:
            m = (
                s.query(UserMemory)
                .filter(UserMemory.id == memory_id, UserMemory.user_id == user_id)
                .first()
            )
            if not m:
                raise HTTPException(404)
            if action == "delete":
                s.delete(m)
            elif action == "deactivate":
                m.active = False
                m.updated_at = datetime.utcnow()
            elif action == "activate":
                m.active = True
                m.updated_at = datetime.utcnow()
            elif action == "update":
                valid = {"personal_facts", "preferences", "relationships", "locations", "projects", "general"}
                if category and category in valid:
                    m.category = category
                if content is not None and content.strip():
                    m.content = content.strip()[:2000]
                if importance is not None:
                    m.importance = max(1, min(5, int(importance)))
                m.updated_at = datetime.utcnow()
            s.commit()
        return RedirectResponse(f"/users/{user_id}/memories", status_code=303)

    @app.get("/calls", response_class=HTMLResponse)
    async def calls_list(request: Request, status: str | None = None):
        if not _is_logged_in(request):
            return RedirectResponse("/login", status_code=303)
        with SessionLocal() as s:
            q = s.query(Call)
            if status:
                q = q.filter(Call.status == status)
            rows = q.order_by(Call.created_at.desc()).limit(200).all()
            # Index users and contacts for display
            user_ids = {r.user_id for r in rows}
            users = {u.id: u for u in s.query(User).filter(User.id.in_(user_ids)).all()} if user_ids else {}
            contact_ids = {r.contact_id for r in rows if r.contact_id}
            contacts = {c.id: c for c in s.query(Contact).filter(Contact.id.in_(contact_ids)).all()} if contact_ids else {}
        return templates.TemplateResponse(
            request,
            "calls.html",
            {"calls": rows, "status_filter": status, "users": users, "contacts": contacts},
        )

    @app.get("/calls/{call_id}", response_class=HTMLResponse)
    async def call_detail(request: Request, call_id: int):
        if not _is_logged_in(request):
            return RedirectResponse("/login", status_code=303)
        with SessionLocal() as s:
            call = s.query(Call).filter(Call.id == call_id).first()
            if not call:
                raise HTTPException(404)
            u = s.query(User).filter(User.id == call.user_id).first()
            c = s.query(Contact).filter(Contact.id == call.contact_id).first() if call.contact_id else None
        return templates.TemplateResponse(
            request, "call_detail.html", {"call": call, "u": u, "contact": c},
        )

    @app.get("/tickets", response_class=HTMLResponse)
    async def tickets(request: Request, status: str | None = None):
        if not _is_logged_in(request):
            return RedirectResponse("/login", status_code=303)
        with SessionLocal() as s:
            q = s.query(FeatureTicket)
            if status:
                q = q.filter(FeatureTicket.status == status)
            rows = q.order_by(FeatureTicket.created_at.desc()).all()
        return templates.TemplateResponse(
            request,
            "tickets.html",
            {"tickets": rows, "status_filter": status},
        )

    @app.get("/tickets/{ticket_id}", response_class=HTMLResponse)
    async def ticket_detail(request: Request, ticket_id: int):
        if not _is_logged_in(request):
            return RedirectResponse("/login", status_code=303)
        with SessionLocal() as s:
            ticket = s.query(FeatureTicket).filter(FeatureTicket.id == ticket_id).first()
            if not ticket:
                raise HTTPException(404)
            reporter = s.query(User).filter(User.id == ticket.user_id).first()
        return templates.TemplateResponse(
            request,
            "ticket_detail.html",
            {"ticket": ticket, "reporter": reporter},
        )

    @app.post("/tickets/{ticket_id}")
    async def ticket_update(
        request: Request,
        ticket_id: int,
        status: str = Form(...),
        admin_notes: str = Form(""),
    ):
        _require_admin(request)
        valid = {"new", "triaged", "in_progress", "done", "rejected"}
        if status not in valid:
            raise HTTPException(400, detail=f"invalid status; must be one of {sorted(valid)}")
        with SessionLocal() as s:
            ticket = s.query(FeatureTicket).filter(FeatureTicket.id == ticket_id).first()
            if not ticket:
                raise HTTPException(404)
            ticket.status = status
            ticket.admin_notes = admin_notes or None
            ticket.updated_at = datetime.utcnow()
            s.commit()
        return RedirectResponse(f"/tickets/{ticket_id}", status_code=303)

    @app.get("/requests", response_class=HTMLResponse)
    async def requests_list(request: Request, phase: str | None = None, user_id: int | None = None):
        if not _is_logged_in(request):
            return RedirectResponse("/login", status_code=303)
        with SessionLocal() as s:
            q = s.query(RequestLog)
            if phase:
                q = q.filter(RequestLog.phase == phase)
            if user_id is not None:
                q = q.filter(RequestLog.user_id == user_id)
            rows = q.order_by(RequestLog.created_at.desc()).limit(500).all()
            # Also surface the most recent terminal phase per trace for grouping hints
            user_ids = {r.user_id for r in rows if r.user_id}
            users = {u.id: u for u in s.query(User).filter(User.id.in_(user_ids)).all()} if user_ids else {}
        return templates.TemplateResponse(
            request,
            "requests.html",
            {
                "rows": rows,
                "users": users,
                "phase_filter": phase,
                "user_filter": user_id,
            },
        )

    @app.get("/requests/{trace_id}", response_class=HTMLResponse)
    async def request_trace(request: Request, trace_id: str):
        if not _is_logged_in(request):
            return RedirectResponse("/login", status_code=303)
        with SessionLocal() as s:
            rows = (
                s.query(RequestLog)
                .filter(RequestLog.trace_id == trace_id)
                .order_by(RequestLog.created_at.asc())
                .all()
            )
            if not rows:
                raise HTTPException(404, detail="trace not found")
            user_id = next((r.user_id for r in rows if r.user_id), None)
            u = s.query(User).filter(User.id == user_id).first() if user_id else None
        return templates.TemplateResponse(
            request,
            "request_trace.html",
            {"rows": rows, "trace_id": trace_id, "u": u},
        )

    @app.get("/healthz")
    async def healthz():
        """Lightweight liveness + key state. Public (no admin session) on
        purpose so it can be poked by external watchers."""
        from datetime import timedelta as _td
        now = datetime.utcnow()
        with SessionLocal() as s:
            last_hb = (
                s.query(RequestLog)
                .filter(RequestLog.phase == "heartbeat")
                .order_by(RequestLog.created_at.desc())
                .first()
            )
            active_agent_turns = (
                s.query(RequestLog)
                .filter(
                    RequestLog.phase == "agent_start",
                    RequestLog.created_at > now - _td(minutes=15),
                )
                .count()
            )
            # crude "is DB reachable": this query itself succeeding implies yes
            db_ok = True
            try:
                s.execute(  # trivial roundtrip
                    __import__("sqlalchemy").text("SELECT 1")
                ).scalar()
            except Exception:
                db_ok = False
        hb_age = (now - last_hb.created_at).total_seconds() if last_hb else None
        return {
            "ok": db_ok and (hb_age is None or hb_age < 600),
            "now": now.isoformat() + "Z",
            "heartbeat_age_s": hb_age,
            "active_agent_turns_recent": active_agent_turns,
            "db_reachable": db_ok,
        }

    return app
