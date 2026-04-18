"""Whisper transcription via OpenAI API. Auto-detects language across EN/FA/RU/ZH and others."""
from __future__ import annotations

import logging
from pathlib import Path

from openai import AsyncOpenAI

from assistant.config import settings

log = logging.getLogger(__name__)


class TranscriptionError(Exception):
    pass


_client: AsyncOpenAI | None = None


def _get_client() -> AsyncOpenAI:
    global _client
    if _client is None:
        if not settings.openai_api_key:
            raise TranscriptionError("OPENAI_API_KEY not set — voice transcription is disabled.")
        _client = AsyncOpenAI(api_key=settings.openai_api_key)
    return _client


async def transcribe_audio(file_path: str | Path) -> tuple[str, str]:
    """Return (text, detected_language_iso). Language is a BCP-47 short code like 'en', 'fa', 'ru', 'zh'."""
    client = _get_client()
    path = Path(file_path)
    with path.open("rb") as f:
        resp = await client.audio.transcriptions.create(
            model="whisper-1",
            file=f,
            response_format="verbose_json",
        )
    text = (getattr(resp, "text", "") or "").strip()
    lang = getattr(resp, "language", "") or ""
    # OpenAI returns English full names ("english") for some models — normalize to 2-letter-ish
    lang_map = {
        "english": "en",
        "persian": "fa",
        "farsi": "fa",
        "russian": "ru",
        "chinese": "zh",
        "mandarin": "zh",
        "arabic": "ar",
        "spanish": "es",
        "french": "fr",
    }
    lang = lang_map.get(lang.lower(), lang.lower()[:2]) if lang else ""
    return text, lang
