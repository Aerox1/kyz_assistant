# Assistant Agent

Multi-tenant Telegram AI assistant with admin dashboard. Tasks, reminders, outbound phone calls via Retell, voice message input via Whisper, natural conversation via Claude.

## Phase status

- [x] **Phase 1** — Scaffold, DB, onboarding, admin dashboard skeleton, tasks/reminders agent
- [ ] **Phase 2** — Voice message input (Whisper), feature-ticket tool
- [ ] **Phase 3** — Retell outbound calls + transcript summaries
- [ ] **Phase 4** — Web search, launchd service

## Setup

```bash
cd "/Users/arashfarahani/Desktop/Work/Assistant Agent"
python3.11 -m venv .venv
source .venv/bin/activate
pip install -e .
mkdir -p data
python scripts/init_db.py
python -m assistant.main
```

Then:
- Telegram: DM `@Kyz_assistant_bot` and send `/start`
- Dashboard: open `http://127.0.0.1:8787` and log in with admin email + password from `.env`

## Project layout

```
src/assistant/
├── main.py          # entry point — runs bot + dashboard + scheduler in one process
├── config.py        # .env loader
├── db.py            # SQLAlchemy models + session
├── i18n.py          # EN/FA/RU/ZH translations
├── bot.py           # Telegram bot + onboarding wizard
├── agent.py         # Claude Agent SDK + tools (tasks, reminders, contacts)
├── dashboard.py     # FastAPI admin panel
├── scheduler.py     # APScheduler (reminders, call polling)
└── templates/       # Jinja2 + HTMX + Tailwind CDN
scripts/
└── init_db.py       # create tables + seed admin
```

## Security

- `.env` is gitignored — never commit
- Dashboard binds to `127.0.0.1` only (no LAN)
- New users require admin approval before they can use the bot
- All outbound calls require user approval in Telegram before dialing
