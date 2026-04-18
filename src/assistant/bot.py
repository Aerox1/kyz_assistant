"""Telegram bot: onboarding wizard, command handlers, free-text/voice → Claude agent."""
from __future__ import annotations

import logging
import tempfile
from datetime import datetime
from pathlib import Path

import pytz
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Message as TgMessage, Update
from telegram.constants import ParseMode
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
from assistant.config import settings
from assistant.db import SessionLocal, User
from assistant.i18n import SUPPORTED_LANGUAGES, t
from assistant.transcription import TranscriptionError, transcribe_audio

log = logging.getLogger(__name__)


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
    await message.reply_text(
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
            await message.reply_text(t(lang, "consent_prompt"),
                                     reply_markup=_consent_markup(lang),
                                     parse_mode=ParseMode.MARKDOWN)
            return
        if not u.name:
            u.onboarding_step = "name"
            s.commit()
            await message.reply_text(t(lang, "ask_name"))
            return
        if u.timezone == "UTC":
            u.onboarding_step = "timezone"
            s.commit()
            await message.reply_text(t(lang, "ask_timezone"))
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
            await message.reply_text(t(lang, "approved"))
            return
        if already_approved:
            u.onboarding_step = "done"
            s.commit()
            await message.reply_text(t(lang, "approved"))
            return

        u.onboarding_step = "awaiting_approval"
        s.commit()

    await message.reply_text(t(lang, "pending_approval", name=name or ""))
    await _notify_admin_new_user_direct(context, name, tg_username, tg_user_id)


# ---------- Handlers ----------

async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Always begin (or restart) onboarding with the language picker — admin included."""
    u = _get_or_create_user(update.effective_user)
    _update_user(update.effective_user.id, onboarding_step="language")
    await _show_language_picker(update.message, u.language)


async def cmd_language(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Change preferred language without running the full onboarding wizard."""
    u = _get_or_create_user(update.effective_user)
    await _show_language_picker(update.message, u.language)


async def on_lang_pick(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    await q.answer()
    lang = q.data.split(":", 1)[1]
    _update_user(q.from_user.id, language=lang)
    await q.edit_message_text(t(lang, "language_set"))

    u = _reload(q.from_user.id)
    # If user is mid-wizard, continue it. Otherwise (done / awaiting_approval / blocked)
    # just update the language and don't disturb their state.
    if u.onboarding_step == "language":
        await _advance_wizard(q.message, q.from_user.id, context)


async def on_consent(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    await q.answer()
    choice = q.data.split(":", 1)[1]
    u = _reload(q.from_user.id)
    lang = u.language or "en"

    if choice == "no":
        await q.edit_message_text(t(lang, "consent_declined"))
        return

    _update_user(q.from_user.id, consent_at=datetime.utcnow())
    await q.edit_message_text(t(lang, "consent_prompt"), parse_mode=ParseMode.MARKDOWN)
    await _advance_wizard(q.message, q.from_user.id, context)


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    u = _get_or_create_user(update.effective_user)
    await update.message.reply_text(t(u.language, "help"))


async def cmd_tasks(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await on_text(update, context, override_text="List my open tasks.")


async def cmd_today(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await on_text(
        update,
        context,
        override_text="Give me a brief of what I should focus on today, including any due tasks or upcoming reminders.",
    )


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE, override_text: str | None = None) -> None:
    tg_user = update.effective_user
    u = _get_or_create_user(tg_user)
    lang = u.language or "en"
    text = override_text or (update.message.text or "").strip()
    if not text:
        return

    # Onboarding wizard: name → timezone → (finalize)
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
            await update.message.reply_text(t(lang, "invalid_timezone"))
            return
        _update_user(tg_user.id, timezone=tz)
        await _advance_wizard(update.message, tg_user.id, context)
        return

    # Blocked / not-yet-approved short-circuits
    if u.status == "blocked":
        await update.message.reply_text(t(lang, "blocked"))
        return
    if u.status != "approved":
        await update.message.reply_text(t(lang, "not_approved_yet"))
        return

    # Approved — hand to Claude agent
    thinking = await update.message.reply_text(t(lang, "thinking"))
    try:
        reply = await run_agent_turn(u, text)
    except Exception as e:
        log.exception("agent turn failed")
        reply = t(lang, "error_generic") + f"\n\n`{e}`"
    try:
        await thinking.edit_text(reply)
    except Exception:
        await update.message.reply_text(reply)


async def on_voice(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    tg_user = update.effective_user
    u = _get_or_create_user(tg_user)
    lang = u.language or "en"

    if u.status == "blocked":
        await update.message.reply_text(t(lang, "blocked"))
        return
    if u.status != "approved":
        await update.message.reply_text(t(lang, "not_approved_yet"))
        return

    progress = await update.message.reply_text(t(lang, "transcribing"))

    voice = update.message.voice or update.message.audio
    if not voice:
        await progress.edit_text(t(lang, "error_generic"))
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
            await progress.edit_text(t(lang, "transcription_empty"))
            return

        heard_header = t(lang, "transcript_heading")
        await progress.edit_text(f"{heard_header}\n{transcript}\n\n{t(lang, 'thinking')}")

        reply = await run_agent_turn(u, transcript)
        final = f"{heard_header}\n{transcript}\n\n{reply}"
        try:
            await progress.edit_text(final)
        except Exception:
            await update.message.reply_text(reply)
    except TranscriptionError as e:
        log.warning("transcription disabled: %s", e)
        await progress.edit_text(t(lang, "transcription_disabled"))
    except Exception as e:
        log.exception("voice handling failed")
        await progress.edit_text(t(lang, "error_generic") + f"\n\n`{e}`")


async def _notify_admin_new_user_direct(
    context: ContextTypes.DEFAULT_TYPE,
    name: str | None,
    username: str | None,
    tid: int,
) -> None:
    try:
        await context.bot.send_message(
            chat_id=settings.admin_telegram_user_id,
            text=t(
                "en",
                "admin_notified_new_user",
                name=name or "?",
                username=username or "?",
                tid=tid,
            ),
        )
    except Exception:
        log.exception("could not notify admin")


# ---------- App factory ----------

def build_application() -> Application:
    app = ApplicationBuilder().token(settings.telegram_bot_token).build()

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CommandHandler("tasks", cmd_tasks))
    app.add_handler(CommandHandler("today", cmd_today))
    app.add_handler(CommandHandler("language", cmd_language))

    app.add_handler(CallbackQueryHandler(on_lang_pick, pattern=r"^lang:"))
    app.add_handler(CallbackQueryHandler(on_consent, pattern=r"^consent:"))

    app.add_handler(MessageHandler(filters.VOICE | filters.AUDIO, on_voice))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    return app
