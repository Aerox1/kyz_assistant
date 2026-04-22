"""Logging configuration: human-readable console, JSON lines file.

Both handlers receive everything at INFO+. The JSON file is grep/jq-able for
post-mortem debugging. Noisy third-party loggers (httpx, apscheduler poll
notices) are stepped down to WARNING so the signal-to-noise stays usable.
"""
from __future__ import annotations

import json
import logging
import logging.handlers
import os
from datetime import datetime
from pathlib import Path


_JSON_RESERVED = {
    "name", "msg", "args", "levelname", "levelno", "pathname", "filename",
    "module", "exc_info", "exc_text", "stack_info", "lineno", "funcName",
    "created", "msecs", "relativeCreated", "thread", "threadName",
    "processName", "process", "message", "asctime", "taskName",
}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict = {
            "ts": datetime.utcfromtimestamp(record.created).isoformat(timespec="milliseconds") + "Z",
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        # pull structured extras set via logger.info("...", extra={...})
        for k, v in record.__dict__.items():
            if k in _JSON_RESERVED or k.startswith("_"):
                continue
            try:
                json.dumps(v)  # only keep serializable values
                payload[k] = v
            except Exception:
                payload[k] = repr(v)
        return json.dumps(payload, ensure_ascii=False)


def setup_logging(log_dir: Path | str = "data/logs") -> None:
    """Install both console and JSON-file handlers. Idempotent."""
    root = logging.getLogger()
    # If handlers already installed by us, don't duplicate.
    if any(getattr(h, "_assistant_installed", False) for h in root.handlers):
        return

    # Wipe any handlers set up by prior basicConfig() so our format wins.
    for h in list(root.handlers):
        root.removeHandler(h)
    root.setLevel(logging.INFO)

    console = logging.StreamHandler()
    console.setLevel(logging.INFO)
    console.setFormatter(logging.Formatter(
        "%(asctime)s %(name)s %(levelname)s %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    ))
    console._assistant_installed = True  # type: ignore[attr-defined]
    root.addHandler(console)

    log_path = Path(log_dir)
    log_path.mkdir(parents=True, exist_ok=True)
    json_file = log_path / "agent.jsonl"
    file_handler = logging.handlers.RotatingFileHandler(
        str(json_file),
        maxBytes=10 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    file_handler.setLevel(logging.INFO)
    file_handler.setFormatter(JsonFormatter())
    file_handler._assistant_installed = True  # type: ignore[attr-defined]
    root.addHandler(file_handler)

    # Quiet known-noisy third-party loggers. Warnings+ still come through.
    for noisy in ("httpx", "httpcore", "telegram.ext.ExtBot",
                  "apscheduler.executors.default", "apscheduler.scheduler"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    logging.getLogger("assistant").info(
        "logging configured",
        extra={"json_file": str(json_file), "pid": os.getpid()},
    )
