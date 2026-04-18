from __future__ import annotations

from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    telegram_bot_token: str
    admin_telegram_user_id: int

    anthropic_api_key: str = ""
    openai_api_key: str = ""

    retell_api_key: str = ""
    retell_agent_id: str = ""
    retell_from_number: str = ""

    # Web-search providers. Set ONE of these to enable the web_search tool.
    # Tavily is preferred (assistant-optimized, includes a direct answer);
    # Brave is used if Tavily isn't configured.
    tavily_api_key: str = ""
    brave_search_api_key: str = ""

    admin_email: str
    admin_password: str
    admin_name: str = "Admin"
    admin_timezone: str = "UTC"

    dashboard_host: str = "127.0.0.1"
    dashboard_port: int = 8787
    session_secret: str

    database_url: str = "sqlite:///./data/assistant.db"


settings = Settings()
