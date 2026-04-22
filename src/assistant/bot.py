"""Telegram bot: onboarding wizard, command handlers, free-text/voice → Claude agent."""
from __future__ import annotations

import asyncio
import logging
import tempfile
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import pytz
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Message as TgMessage, Update
from telegram.constants import ParseMode
from telegram.error import NetworkError, TimedOut
from telegram.ext import (
    Application,
    ApplicationBuilder,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from assistant.agent import run_agent_turn
from assistant.astrology import fetch_daily_horoscope, sign_meta
from assistant.bot_send import edit_text, reply_text, send_text
from assistant.config import settings
from assistant.db import SessionLocal, User
from assistant.i18n import SUPPORTED_LANGUAGES, t
from assistant.trace import bind_user, log_phase, trace_scope
from assistant.transcription import TranscriptionError, transcribe_audio

log = logging.getLogger(__name__)

# Each user's messages are serialized through a per-user asyncio.Lock — we
# never race on rebuilding history mid-turn, and spam-typing queues cleanly.
_user_locks: dict[int, asyncio.Lock] = defaultdict(asyncio.Lock)

# Bound every agent turn. Claude subprocess occasionally hangs; surface to the
# user as a graceful timeout instead of eternal "Thinking...".
AGENT_TIMEOUT_S = 120.0


# ---------- User lookup / creation ----------

def _get_or_create_user(tg_user) -> User:
    with SessionLocal() as s:
        u = s.query(User).filter(User.telegram_user_id == tg_user.id).first()
        if u:
            return u
        is_admin = tg_user.id == settings.admin_telegram_user_id
        u = User(
            telegram_user_id=tg_user.id,
            telegram_username=tg_user.username,
            name=None,
            status="approved" if is_admin else "pending",
            onboarding_step="language",
            is_admin=is_admin,
            approved_at=datetime.utcnow() if is_admin else None,
        )
        s.add(u)
        s.commit()
        s.refresh(u)
        return u


def _update_user(tg_user_id: int, **fields) -> User:
    with SessionLocal() as s:
        u = s.query(User).filter(User.telegram_user_id == tg_user_id).first()
        for k, v in fields.items():
            setattr(u, k, v)
        s.commit()
        s.refresh(u)
        return u


def _reload(tg_user_id: int) -> User:
    with SessionLocal() as s:
        return s.query(User).filter(User.telegram_user_id == tg_user_id).first()


# ---------- UI helpers ----------

def _language_picker_markup() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton(label, callback_data=f"lang:{code}")]
         for code, label in SUPPORTED_LANGUAGES.items()]
    )


def _consent_markup(lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [[
            InlineKeyboardButton(t(lang, "btn_agree"), callback_data="consent:yes"),
            InlineKeyboardButton(t(lang, "btn_decline"), callback_data="consent:no"),
        ]]
    )


async def _show_language_picker(message: TgMessage, current_lang: str | None) -> None:
    await reply_text(
        message,
        t(current_lang or "en", "pick_language"),
        reply_markup=_language_picker_markup(),
    )


# ---------- Onboarding advance ----------

async def _advance_wizard(message: TgMessage, tg_user_id: int, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Figure out the next needed onboarding step based on what's filled, and dispatch UI."""
    with SessionLocal() as s:
        u = s.query(User).filter(User.telegram_user_id == tg_user_id).first()
        lang = u.language or "en"

        if not u.consent_at:
            u.onboarding_step = "consent"
            s.commit()
            await reply_text(message, t(lang, "consent_prompt"),
                             reply_markup=_consent_markup(lang),
                             parse_mode=ParseMode.MARKDOWN)
            return
        if not u.name:
            u.onboarding_step = "name"
            s.commit()
            await reply_text(message, t(lang, "ask_name"))
            return
        if u.timezone == "UTC":
            u.onboarding_step = "timezone"
            s.commit()
            await reply_text(message, t(lang, "ask_timezone"))
            return

        # Astrology sub-flow: birth_date → birth_time → birth_city.
        # Skipping birth_date flips astrology_enabled=False, so repeated runs
        # bypass this whole section. `onboarding_step` is the sole state marker
        # — once a step is answered/skipped, handle_onboarding_text advances
        # the step before calling us back, which threads us through cleanly.
        if u.astrology_enabled:
            if not u.birth_date and u.onboarding_step not in (
                "birth_time", "birth_city", "done", "awaiting_approval"
            ):
                u.onboarding_step = "birth_date"
                s.commit()
                await reply_text(message, t(lang, "ask_birth_date"),
                                 parse_mode=ParseMode.MARKDOWN)
                return
            if (u.birth_date and not u.birth_time
                    and u.onboarding_step not in (
                        "birth_city", "done", "awaiting_approval")):
                u.onboarding_step = "birth_time"
                s.commit()
                await reply_text(message, t(lang, "ask_birth_time"),
                                 parse_mode=ParseMode.MARKDOWN)
                return
            if (u.birth_date and not u.birth_city
                    and u.onboarding_step not in ("done", "awaiting_approval")):
                u.onboarding_step = "birth_city"
                s.commit()
                await reply_text(message, t(lang, "ask_birth_city"),
                                 parse_mode=ParseMode.MARKDOWN)
                return

        # Everything is filled — finalize
        is_admin = u.is_admin
        name = u.name
        tg_username = u.telegram_username
        already_approved = u.status == "approved"

        if is_admin:
            u.status = "approved"
            if not u.approved_at:
                u.approved_at = datetime.utcnow()
            u.onboarding_step = "done"
            s.commit()
            await reply_text(message, t(lang, "approved"))
            return
        if already_approved:
            u.onboarding_step = "done"
            s.commit()
            await reply_text(message, t(lang, "approved"))
            return

        u.onboarding_step = "awaiting_approval"
        s.commit()

    await reply_text(message, t(lang, "pending_approval", name=name or ""))
    await _notify_admin_new_user_direct(context, name, tg_username, tg_user_id)


# ---------- Handlers ----------

def _update_id(update: Update) -> int | None:
    return getattr(update, "update_id", None)


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Always begin (or restart) onboarding with the language picker — admin included."""
    tg_user = update.effective_user
    async with trace_scope(handler="cmd_start", telegram_user_id=tg_user.id,
                           update_id=_update_id(update)):
        u = _get_or_create_user(tg_user)
        bind_user(u.id)
        _update_user(tg_user.id, onboarding_step="language")
        await _show_language_picker(update.message, u.language)


async def cmd_language(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Change preferred language without running the full onboarding wizard."""
    tg_user = update.effective_user
    async with trace_scope(handler="cmd_language", telegram_user_id=tg_user.id,
                           update_id=_update_id(update)):
        u = _get_or_create_user(tg_user)
        bind_user(u.id)
        await _show_language_picker(update.message, u.language)


async def on_lang_pick(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    async with trace_scope(handler="on_lang_pick", telegram_user_id=q.from_user.id,
                           update_id=_update_id(update)):
        await q.answer()
        lang = q.data.split(":", 1)[1]
        _update_user(q.from_user.id, language=lang)
        await edit_text(q.message, t(lang, "language_set"))

        u = _reload(q.from_user.id)
        if u:
            bind_user(u.id)
        # If user is mid-wizard, continue it. Otherwise just update the language
        # and don't disturb their state.
        if u and u.onboarding_step == "language":
            await _advance_wizard(q.message, q.from_user.id, context)


async def on_consent(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    async with trace_scope(handler="on_consent", telegram_user_id=q.from_user.id,
                           update_id=_update_id(update)):
        await q.answer()
        choice = q.data.split(":", 1)[1]
        u = _reload(q.from_user.id)
        lang = u.language if u else "en"
        if u:
            bind_user(u.id)

        if choice == "no":
            await edit_text(q.message, t(lang, "consent_declined"))
            return

        _update_user(q.from_user.id, consent_at=datetime.utcnow())
        await edit_text(q.message, t(lang, "consent_prompt"), parse_mode=ParseMode.MARKDOWN)
        await _advance_wizard(q.message, q.from_user.id, context)


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    tg_user = update.effective_user
    async with trace_scope(handler="cmd_help", telegram_user_id=tg_user.id,
                           update_id=_update_id(update)):
        u = _get_or_create_user(tg_user)
        bind_user(u.id)
        await reply_text(update.message, t(u.language, "help"))


async def cmd_tasks(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await on_text(update, context, override_text="List my open tasks.")


async def cmd_reminders(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await on_text(update, context, override_text="List my active reminders.")


async def cmd_today(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await on_text(
        update,
        context,
        override_text="Give me a brief of what I should focus on today, including any due tasks or upcoming reminders.",
    )


async def cmd_horoscope(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """On-demand daily horoscope for the user's sun sign."""
    tg_user = update.effective_user
    async with trace_scope(handler="cmd_horoscope", telegram_user_id=tg_user.id,
                           update_id=_update_id(update)):
        u = _get_or_create_user(tg_user)
        bind_user(u.id)
        lang = u.language or "en"
        if not u.sun_sign:
            await reply_text(update.message, t(lang, "horoscope_no_sign"))
            return
        result = await fetch_daily_horoscope(u.sun_sign)
        meta = sign_meta(u.sun_sign)
        if not result.get("ok"):
            log_phase("error", error=f"horoscope fetch: {result.get('error')}")
            await reply_text(update.message, t(lang, "horoscope_unavailable"))
            return
        header = t(lang, "horoscope_header",
                   emoji=meta["emoji"],
                   sign=u.sun_sign.capitalize(),
                   date=result.get("date") or "")
        await reply_text(
            update.message,
            f"{header}\n\n{result['text']}",
            parse_mode=ParseMode.MARKDOWN,
        )


async def cmd_astrology(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Show astrology settings; supports inline `reset`, `on`, `off` commands
    via the argument list (e.g. `/astrology off`)."""
    tg_user = update.effective_user
    async with trace_scope(handler="cmd_astrology", telegram_user_id=tg_user.id,
                           update_id=_update_id(update)):
        u = _get_or_create_user(tg_user)
        bind_user(u.id)
        lang = u.language or "en"
        arg = ""
        if context.args:
            arg = " ".join(context.args).strip().lower()

        if arg == "reset":
            _update_user(tg_user.id,
                         birth_date=None, birth_time=None, birth_city=None,
                         birth_latitude=None, birth_longitude=None,
                         sun_sign=None, astrology_enabled=True,
                         onboarding_step="birth_date")
            await reply_text(update.message, t(lang, "astrology_reset"))
            await _advance_wizard(update.message, tg_user.id, context)
            return
        if arg == "off":
            _update_user(tg_user.id, astrology_enabled=False)
            await reply_text(update.message, t(lang, "astrology_disabled"))
            return
        if arg == "on":
            _update_user(tg_user.id, astrology_enabled=True)
            await reply_text(update.message, t(lang, "astrology_enabled_msg"))
            if not u.birth_date:
                _update_user(tg_user.id, onboarding_step="birth_date")
                await _advance_wizard(update.message, tg_user.id, context)
            return

        # No arg — show current settings.
        fresh = _reload(tg_user.id)
        sign_line = (
            f"{sign_meta(fresh.sun_sign)['emoji']} {fresh.sun_sign.capitalize()}"
            if fresh.sun_sign else "—"
        )
        date_line = fresh.birth_date.strftime("%Y-%m-%d") if fresh.birth_date else "—"
        time_line = fresh.birth_time or "—"
        city_line = fresh.birth_city or "—"
        enabled_line = "on" if fresh.astrology_enabled else "off"
        await reply_text(
            update.message,
            t(lang, "astrology_menu",
              sign_line=sign_line,
              date_line=date_line,
              time_line=time_line,
              city_line=city_line,
              enabled_line=enabled_line),
        )


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE, override_text: str | None = None) -> None:
    tg_user = update.effective_user
    async with trace_scope(handler="on_text", telegram_user_id=tg_user.id,
                           update_id=_update_id(update)):
        u = _get_or_create_user(tg_user)
        bind_user(u.id)
        lang = u.language or "en"
        text = override_text or (update.message.text or "").strip()
        if not text:
            return

        # Onboarding wizard steps feed through the same handler.
        if u.onboarding_step == "name":
            name = text[:80]
            _update_user(tg_user.id, name=name)
            await _advance_wizard(update.message, tg_user.id, context)
            return

        if u.onboarding_step == "timezone":
            tz = text.strip()
            try:
                pytz.timezone(tz)
            except Exception:
                await reply_text(update.message, t(lang, "invalid_timezone"))
                return
            _update_user(tg_user.id, timezone=tz)
            await _advance_wizard(update.message, tg_user.id, context)
            return

        # Extended onboarding (birth info for astrology). The onboarding module
        # is loaded lazily so the reliability layer doesn't hard-depend on it.
        try:
            from assistant.onboarding import handle_onboarding_text
            handled = await handle_onboarding_text(u, text, update.message, context)
            if handled:
                return
        except ImportError:
            pass

        # Blocked / not-yet-approved short-circuits
        if u.status == "blocked":
            await reply_text(update.message, t(lang, "blocked"))
            return
        if u.status != "approved":
            await reply_text(update.message, t(lang, "not_approved_yet"))
            return

        # Approved — hand to Claude agent (serialized per-user + timed out)
        thinking = await reply_text(update.message, t(lang, "thinking"))
        lock = _user_locks[tg_user.id]
        async with lock:
            log_phase("agent_start", detail=f"prompt_len={len(text)}")
            try:
                reply = await asyncio.wait_for(
                    run_agent_turn(u, text),
                    timeout=AGENT_TIMEOUT_S,
                )
                log_phase("agent_done", detail=f"reply_len={len(reply)}")
            except asyncio.TimeoutError:
                log_phase("timeout", error=f"agent > {AGENT_TIMEOUT_S}s")
                reply = t(lang, "error_generic") + f"\n\n⏱️ timed out after {int(AGENT_TIMEOUT_S)}s — try again"
            except Exception as e:
                log.exception("agent turn failed")
                log_phase("error", error=f"{type(e).__name__}: {e}")
                reply = t(lang, "error_generic") + f"\n\n`{e}`"

        if thinking is not None:
            delivered = await edit_text(thinking, reply)
            if delivered is None:
                # Edit + fallback reply both failed; log already captured.
                pass
        else:
            # Original "Thinking..." never got delivered — try a fresh reply directly.
            await reply_text(update.message, reply)


async def on_voice(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    tg_user = update.effective_user
    async with trace_scope(handler="on_voice", telegram_user_id=tg_user.id,
                           update_id=_update_id(update)):
        u = _get_or_create_user(tg_user)
        bind_user(u.id)
        lang = u.language or "en"

        if u.status == "blocked":
            await reply_text(update.message, t(lang, "blocked"))
            return
        if u.status != "approved":
            await reply_text(update.message, t(lang, "not_approved_yet"))
            return

        progress = await reply_text(update.message, t(lang, "transcribing"))

        voice = update.message.voice or update.message.audio
        if not voice:
            if progress is not None:
                await edit_text(progress, t(lang, "error_generic"))
            return

        try:
            tg_file = await context.bot.get_file(voice.file_id)
            with tempfile.NamedTemporaryFile(suffix=".ogg", delete=False) as tmp:
                tmp_path = Path(tmp.name)
            await tg_file.download_to_drive(custom_path=str(tmp_path))

            try:
                transcript, _detected = await transcribe_audio(tmp_path)
            finally:
                try:
                    tmp_path.unlink()
                except Exception:
                    pass

            if not transcript:
                if progress is not None:
                    await edit_text(progress, t(lang, "transcription_empty"))
                return

            heard_header = t(lang, "transcript_heading")
            if progress is not None:
                await edit_text(progress, f"{heard_header}\n{transcript}\n\n{t(lang, 'thinking')}")

            lock = _user_locks[tg_user.id]
            async with lock:
                log_phase("agent_start", detail=f"voice_len={len(transcript)}")
                try:
                    reply = await asyncio.wait_for(
                        run_agent_turn(u, transcript),
                        timeout=AGENT_TIMEOUT_S,
                    )
                    log_phase("agent_done", detail=f"reply_len={len(reply)}")
                except asyncio.TimeoutError:
                    log_phase("timeout", error=f"agent > {AGENT_TIMEOUT_S}s")
                    reply = t(lang, "error_generic") + f"\n\n⏱️ timed out"
                except Exception as e:
                    log.exception("agent turn (voice) failed")
                    log_phase("error", error=f"{type(e).__name__}: {e}")
                    reply = t(lang, "error_generic") + f"\n\n`{e}`"

            final = f"{heard_header}\n{transcript}\n\n{reply}"
            if progress is not None:
                delivered = await edit_text(progress, final)
                if delivered is None:
                    await reply_text(update.message, reply)
            else:
                await reply_text(update.message, reply)
        except TranscriptionError as e:
            log.warning("transcription disabled: %s", e)
            log_phase("error", error=f"TranscriptionError: {e}")
            if progress is not None:
                await edit_text(progress, t(lang, "transcription_disabled"))
        except Exception as e:
            log.exception("voice handling failed")
            log_phase("error", error=f"{type(e).__name__}: {e}")
            if progress is not None:
                await edit_text(progress, t(lang, "error_generic") + f"\n\n`{e}`")
            else:
                await reply_text(update.message, t(lang, "error_generic"))


async def _notify_admin_new_user_direct(
    context: ContextTypes.DEFAULT_TYPE,
    name: str | None,
    username: str | None,
    tid: int,
) -> None:
    await send_text(
        context.bot,
        chat_id=settings.admin_telegram_user_id,
        text=t(
            "en",
            "admin_notified_new_user",
            name=name or "?",
            username=username or "?",
            tid=tid,
        ),
    )


# ---------- App factory ----------

async def _on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Swallow transient Telegram network errors so PTB doesn't crash the handler.
    Anything else gets logged with full traceback for debugging."""
    err = context.error
    if isinstance(err, (NetworkError, TimedOut)):
        log.warning("telegram transient network error: %s", err)
        return
    log.exception("unhandled exception in telegram handler", exc_info=err)


def build_application() -> Application:
    app = ApplicationBuilder().token(settings.telegram_bot_token).build()

    app.add_error_handler(_on_error)

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CommandHandler("tasks", cmd_tasks))
    app.add_handler(CommandHandler("reminders", cmd_reminders))
    app.add_handler(CommandHandler("today", cmd_today))
    app.add_handler(CommandHandler("language", cmd_language))
    app.add_handler(CommandHandler("horoscope", cmd_horoscope))
    app.add_handler(CommandHandler("astrology", cmd_astrology))

    app.add_handler(CallbackQueryHandler(on_lang_pick, pattern=r"^lang:"))
    app.add_handler(CallbackQueryHandler(on_consent, pattern=r"^consent:"))

    app.add_handler(MessageHandler(filters.VOICE | filters.AUDIO, on_voice))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    return app
