"""Settings for one WhatsApp business phone number, read from the environment.

    WHATSAPP_ACCESS_TOKEN          permanent system-user token (secret)
    WHATSAPP_PHONE_NUMBER_ID       the business phone number's ID (WhatsApp Manager / API Setup)
    WHATSAPP_BUSINESS_ACCOUNT_ID   the WhatsApp Business Account (WABA) ID: templates live here
    WHATSAPP_APP_SECRET            the Meta app's secret: checks that webhooks really come from Meta (secret)
    WHATSAPP_VERIFY_TOKEN          any long random text; typed into the app's webhook settings too (secret)
    WHATSAPP_GRAPH_VERSION         Graph API version, default v26.0
    WHATSAPP_DEFAULT_COUNTRY_CODE  added to local numbers ("91234567" -> "96891234567"), default 968
"""

from __future__ import annotations

import os
from dataclasses import dataclass

GRAPH_VERSION = "v26.0"


@dataclass(frozen=True)
class WhatsAppConfig:
    access_token: str = ""
    phone_number_id: str = ""
    business_account_id: str = ""
    app_secret: str = ""
    verify_token: str = ""
    graph_version: str = GRAPH_VERSION
    api_base: str = "https://graph.facebook.com"
    default_country_code: str = "968"
    timeout_seconds: float = 15.0

    @classmethod
    def from_env(cls, prefix: str = "WHATSAPP_") -> "WhatsAppConfig":
        env = lambda name, default="": os.environ.get(prefix + name, default).strip()  # noqa: E731
        return cls(access_token=env("ACCESS_TOKEN"), phone_number_id=env("PHONE_NUMBER_ID"),
                   business_account_id=env("BUSINESS_ACCOUNT_ID"), app_secret=env("APP_SECRET"),
                   verify_token=env("VERIFY_TOKEN"), graph_version=env("GRAPH_VERSION", GRAPH_VERSION) or GRAPH_VERSION,
                   api_base=env("API_BASE", "https://graph.facebook.com") or "https://graph.facebook.com",
                   default_country_code=env("DEFAULT_COUNTRY_CODE", "968") or "968")

    @property
    def can_send(self) -> bool:
        return bool(self.access_token and self.phone_number_id)

    @property
    def can_receive(self) -> bool:
        """Webhooks are only accepted when both secrets are set (no unsigned traffic)."""
        return bool(self.app_secret and self.verify_token)

    def missing(self) -> list[str]:
        """The settings still empty, by environment variable name (never their values)."""
        names = {"ACCESS_TOKEN": self.access_token, "PHONE_NUMBER_ID": self.phone_number_id,
                 "BUSINESS_ACCOUNT_ID": self.business_account_id, "APP_SECRET": self.app_secret,
                 "VERIFY_TOKEN": self.verify_token}
        return [f"WHATSAPP_{k}" for k, v in names.items() if not v]
