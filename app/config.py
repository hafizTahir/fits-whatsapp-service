"""Settings from the environment (.env). Secrets are only ever read here, never logged."""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    APP_ENV: str = "dev"                         # dev | test | production
    DATABASE_URL: str = "sqlite:///./data/whatsapp.db"
    LOG_LEVEL: str = "INFO"
    LOG_FORMAT: str = "text"                     # text | json

    # Dashboard sign-in (one admin account; apps use API keys)
    ADMIN_USER: str = "admin"
    ADMIN_PASSWORD: str = ""                      # required in production
    SESSION_SECRET: str = ""                      # 32+ random characters; signs dashboard sessions
    SESSION_HOURS: int = 8

    # Meta Cloud API (see docs/setup-meta.md)
    WHATSAPP_ACCESS_TOKEN: str = ""
    WHATSAPP_PHONE_NUMBER_ID: str = ""
    WHATSAPP_BUSINESS_ACCOUNT_ID: str = ""
    WHATSAPP_APP_SECRET: str = ""
    WHATSAPP_VERIFY_TOKEN: str = ""
    WHATSAPP_GRAPH_VERSION: str = "v26.0"
    WHATSAPP_API_BASE: str = "https://graph.facebook.com"   # only changed for tests or a mock
    WHATSAPP_DEFAULT_COUNTRY_CODE: str = "968"

    # Forwarding to client apps
    DELIVERY_ATTEMPTS: int = 6                    # then the delivery is marked failed (retry from the dashboard)
    DELIVERY_TIMEOUT_SECONDS: float = 10.0
    OWNER_HOURS: int = 24                         # a conversation stays with the app that last used it

    CORS_ORIGINS: str = ""                        # comma-separated, for a dashboard served elsewhere in dev

    @property
    def production(self) -> bool:
        return self.APP_ENV == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
