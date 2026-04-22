"""Entry point: runs Telegram bot + FastAPI dashboard + APScheduler in one asyncio loop."""
from __future__ import annotations

import asyncio
import logging
import signal
from datetime import datetime, timedelta

import uvicorn

from assistant.bot import build_application
from assistant.config import settings
from assistant.dashboard import build_app as build_dashboard_app
from assistant.db import RequestLog, SessionLocal, init_db
from assistant.logging_setup import setup_logging
from assistant.scheduler import build_scheduler
from assistant.trace import log_phase


setup_logging()
log = logging.getLogger("assistant")


HEARTBEAT_INTERVAL_S = 5 * 60  # 5 min
ORPHAN_THRESHOLD = timedelta(minutes=15)


def _recover_orphans() -> int:
    """Any RequestLog row with phase=agent_start that has no matching
    agent_done/error/timeout within ORPHAN_THRESHOLD is considered orphaned
    (server crash mid-turn). Flip to `orphaned` so they show up on the dashboard
    and don't mislead debugging. Returns count flipped.
    """
    cutoff = datetime.utcnow() - ORPHAN_THRESHOLD
    flipped = 0
    with SessionLocal() as s:
        stuck = (
            s.query(RequestLog)
            .filter(
                RequestLog.phase == "agent_start",
                RequestLog.created_at < cutoff,
            )
            .all()
        )
        for row in stuck:
            if not row.trace_id:
                continue
            terminal = (
                s.query(RequestLog)
                .filter(
                    RequestLog.trace_id == row.trace_id,
                    RequestLog.phase.in_(["agent_done", "error", "timeout", "orphaned"]),
                )
                .first()
            )
            if terminal:
                continue
            s.add(RequestLog(
                trace_id=row.trace_id,
                user_id=row.user_id,
                telegram_user_id=row.telegram_user_id,
                update_id=row.update_id,
                handler=row.handler,
                phase="orphaned",
                detail="recovered by startup",
                created_at=datetime.utcnow(),
            ))
            flipped += 1
        s.commit()
    return flipped


async def _heartbeat_loop(stop: asyncio.Event) -> None:
    """Emit a heartbeat phase every HEARTBEAT_INTERVAL_S. Gaps in this timeline
    on the dashboard signal an outage even if no user sent a message."""
    while not stop.is_set():
        try:
            log_phase("heartbeat")
        except Exception:
            log.exception("heartbeat failed")
        try:
            await asyncio.wait_for(stop.wait(), timeout=HEARTBEAT_INTERVAL_S)
        except asyncio.TimeoutError:
            continue


async def _run() -> None:
    init_db()
    flipped = _recover_orphans()
    if flipped:
        log.warning("startup: flipped %d orphaned agent turns", flipped)

    tg_app = build_application()
    await tg_app.initialize()
    await tg_app.start()
    await tg_app.updater.start_polling()
    log.info("Telegram bot polling started")

    sched = build_scheduler(tg_app.bot)
    sched.start()
    log.info("Scheduler started")

    dashboard = build_dashboard_app()
    cfg = uvicorn.Config(
        dashboard,
        host=settings.dashboard_host,
        port=settings.dashboard_port,
        log_level="info",
        access_log=False,
    )
    server = uvicorn.Server(cfg)
    log.info("Dashboard at http://%s:%s", settings.dashboard_host, settings.dashboard_port)

    stop_event = asyncio.Event()

    def _stop(*_):
        stop_event.set()

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, _stop)
        except NotImplementedError:
            pass

    server_task = asyncio.create_task(server.serve())
    stop_task = asyncio.create_task(stop_event.wait())
    heartbeat_task = asyncio.create_task(_heartbeat_loop(stop_event))

    done, pending = await asyncio.wait(
        {server_task, stop_task}, return_when=asyncio.FIRST_COMPLETED
    )

    log.info("Shutting down...")
    server.should_exit = True
    sched.shutdown(wait=False)
    await tg_app.updater.stop()
    await tg_app.stop()
    await tg_app.shutdown()
    heartbeat_task.cancel()
    for task in pending:
        task.cancel()


def main() -> None:
    try:
        asyncio.run(_run())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
