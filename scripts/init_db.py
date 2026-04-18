"""Create all tables and seed the admin account from .env."""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

# Ensure data dir exists before SQLAlchemy opens the sqlite file
(ROOT / "data").mkdir(parents=True, exist_ok=True)

import bcrypt  # noqa: E402

from assistant.config import settings  # noqa: E402
from assistant.db import Admin, SessionLocal, User, init_db  # noqa: E402


def main() -> None:
    init_db()
    print("✓ Tables created/verified")

    with SessionLocal() as s:
        admin = s.query(Admin).filter(Admin.email == settings.admin_email).first()
        pw_hash = bcrypt.hashpw(settings.admin_password.encode(), bcrypt.gensalt()).decode()
        if admin:
            admin.password_hash = pw_hash
            admin.name = settings.admin_name
            print(f"✓ Admin password updated for {admin.email}")
        else:
            s.add(Admin(email=settings.admin_email, password_hash=pw_hash, name=settings.admin_name))
            print(f"✓ Admin created: {settings.admin_email}")

        # Seed admin user row (Telegram side). The admin still runs the onboarding
        # wizard (language → consent → name → timezone) the first time they /start —
        # this is how they set their preferred language. Status stays "approved"
        # so they can chat with the agent as soon as the wizard finishes.
        u = s.query(User).filter(User.telegram_user_id == settings.admin_telegram_user_id).first()
        if not u:
            s.add(
                User(
                    telegram_user_id=settings.admin_telegram_user_id,
                    name=None,
                    language="en",
                    timezone="UTC",
                    status="approved",
                    onboarding_step="language",
                    is_admin=True,
                )
            )
            print(f"✓ Admin user (telegram {settings.admin_telegram_user_id}) seeded (pending onboarding)")
        else:
            u.is_admin = True
            u.status = "approved"
            print(f"✓ Admin user (telegram {settings.admin_telegram_user_id}) verified")

        s.commit()

    print("\nDone. Start the app with:  python -m assistant.main")


if __name__ == "__main__":
    main()
