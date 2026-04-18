"""Entry point: runs Telegram bot + FastAPI dashboard + APScheduler in one asyncio loop."""
from __future__ import annotations

import asyncio
import logging
import signal

import uvicorn

from assistant.bot import build_application
from assistant.config import settings
from assistant.dashboard import build_app as build_dashboard_app
from assistant.scheduler import build_scheduler


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(name)s %(levelname)s %(message)s",
)
log = logging.getLogger("assistant")


async def _run() -> None:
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

    done, pending = await asyncio.wait(
        {server_task, stop_task}, return_when=asyncio.FIRST_COMPLETED
    )

    log.info("Shutting down...")
    server.should_exit = True
    sched.shutdown(wait=False)
    await tg_app.updater.stop()
    await tg_app.stop()
    await tg_app.shutdown()
    for task in pending:
        task.cancel()


def main() -> None:
    try:
        asyncio.run(_run())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
