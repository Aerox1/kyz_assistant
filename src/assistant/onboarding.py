"""Extended onboarding steps for birth info (used for daily astrology hints).

The base onboarding flow (language → consent → name → timezone) stays in bot.py.
This module handles the optional astrology sub-flow that runs AFTER timezone:

    birth_date → birth_time → birth_city → done

Every step accepts "skip" as a free pass. Skipping the birth date flips
`astrology_enabled=False`, which makes future `_advance_wizard` calls bypass
the whole section.

The module is loaded lazily from bot.py so the reliability layer can run even
if this file is broken — onboarding degradation beats boot crash.
"""
from __future__ import annotations

import logging
from datetime import date, datetime
from typing import TYPE_CHECKING

from telegram import Message as TgMessage
from telegram.ext import ContextTypes

from assistant.astrology import geocode_city, sign_meta, sun_sign_for
from assistant.bot_send import reply_text
from assistant.db import SessionLocal, User
from assistant.i18n import t

if TYPE_CHECKING:
    pass

log = logging.getLogger(__name__)

# Steps that this module owns. The wizard delegates to us only when
# `onboarding_step` is one of these.
BIRTH_STEPS = {"birth_date", "birth_time", "birth_city"}

# Any form of "skip" in the four supported UI languages.
_SKIP_TOKENS = {
    "skip", "пропустить", "رد شدن", "رد", "skipped", "no", "none", "跳过", "no thanks",
}


def _is_skip(text: str) -> bool:
    return text.strip().lower() in _SKIP_TOKENS


def _parse_birth_date(text: str) -> date | None:
    """Accept YYYY-MM-DD, DD/MM/YYYY, DD.MM.YYYY, DD-MM-YYYY.

    Month/day ambiguity (US vs EU) is resolved by rejecting anything > 12 in the
    first slot for slash format and treating it as day-first. For plain numeric
    input like 04/05/1990 we default to DD/MM/YYYY (day first). This matches the
    UAE/EU convention the primary user is in.
    """
    t_ = text.strip()
    # ISO first — unambiguous
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d"):
        try:
            return datetime.strptime(t_, fmt).date()
        except ValueError:
            continue
    # Day-first fallbacks
    for fmt in ("%d/%m/%Y", "%d.%m.%Y", "%d-%m-%Y", "%d %m %Y"):
        try:
            return datetime.strptime(t_, fmt).date()
        except ValueError:
            continue
    return None


def _parse_birth_time(text: str) -> str | None:
    """Accept HH:MM (24h) or H:MM; return canonical HH:MM or None."""
    t_ = text.strip()
    for fmt in ("%H:%M", "%H.%M", "%H %M"):
        try:
            dt = datetime.strptime(t_, fmt)
            return dt.strftime("%H:%M")
        except ValueError:
            continue
    # Also accept bare integer like "9" → "09:00"
    if t_.isdigit() and 0 <= int(t_) <= 23:
        return f"{int(t_):02d}:00"
    return None


def _update_user(tg_user_id: int, **fields) -> User:
    with SessionLocal() as s:
        u = s.query(User).filter(User.telegram_user_id == tg_user_id).first()
        for k, v in fields.items():
            setattr(u, k, v)
        s.commit()
        s.refresh(u)
        return u


async def handle_onboarding_text(
    user: User,
    text: str,
    message: TgMessage,
    context: ContextTypes.DEFAULT_TYPE,
) -> bool:
    """Parse one birth-info onboarding response. Returns True if consumed.

    The caller (bot.on_text) uses the return to short-circuit — if we returned
    True, don't fall through to the agent.
    """
    step = user.onboarding_step
    lang = user.language or "en"

    if step not in BIRTH_STEPS:
        return False

    # Deferred import avoids circular dep at module load.
    from assistant.bot import _advance_wizard

    if step == "birth_date":
        if _is_skip(text):
            _update_user(user.telegram_user_id,
                         astrology_enabled=False,
                         onboarding_step="done")
            await reply_text(message, t(lang, "birth_info_skipped"))
            await _advance_wizard(message, user.telegram_user_id, context)
            return True

        d = _parse_birth_date(text)
        if not d:
            await reply_text(message, t(lang, "invalid_birth_date"))
            return True
        today = date.today()
        if d > today or d.year < 1900:
            await reply_text(message, t(lang, "invalid_birth_date"))
            return True

        sign = sun_sign_for(d)
        meta = sign_meta(sign)
        _update_user(user.telegram_user_id, birth_date=d, sun_sign=sign)
        await reply_text(
            message,
            t(lang, "birth_date_saved",
              date=d.strftime("%Y-%m-%d"),
              sign=sign.capitalize(),
              emoji=meta["emoji"]),
        )
        await _advance_wizard(message, user.telegram_user_id, context)
        return True

    if step == "birth_time":
        if _is_skip(text):
            _update_user(user.telegram_user_id,
                         birth_time=None,
                         onboarding_step="birth_city")
            await _advance_wizard(message, user.telegram_user_id, context)
            return True
        hhmm = _parse_birth_time(text)
        if not hhmm:
            await reply_text(message, t(lang, "invalid_birth_time"))
            return True
        _update_user(user.telegram_user_id, birth_time=hhmm)
        await _advance_wizard(message, user.telegram_user_id, context)
        return True

    if step == "birth_city":
        if _is_skip(text):
            _update_user(user.telegram_user_id,
                         birth_city=None,
                         onboarding_step="done")
            await _advance_wizard(message, user.telegram_user_id, context)
            return True

        result = await geocode_city(text)
        if result.get("ok"):
            _update_user(user.telegram_user_id,
                         birth_city=result["display_name"],
                         birth_latitude=result["latitude"],
                         birth_longitude=result["longitude"],
                         onboarding_step="done")
            await reply_text(
                message,
                t(lang, "birth_city_saved", city=result["display_name"]),
            )
        else:
            # Geocoding is best-effort; still save the free text so the brief
            # can mention it even without coords.
            _update_user(user.telegram_user_id,
                         birth_city=text.strip()[:120],
                         onboarding_step="done")
            await reply_text(
                message,
                t(lang, "birth_city_saved_no_geo", city=text.strip()[:120]),
            )
        await _advance_wizard(message, user.telegram_user_id, context)
        return True

    return False
