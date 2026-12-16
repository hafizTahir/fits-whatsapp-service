"""Phone numbers and user IDs as WhatsApp wants them."""

from __future__ import annotations

import re

#: Business-scoped user ID: a country prefix, a dot, then letters and digits ("OM.1A2B3C...").
_BSUID = re.compile(r"^[A-Z]{2}\.[A-Za-z0-9_-]{6,}$")


def is_bsuid(value: str) -> bool:
    return bool(_BSUID.match(value or ""))


def normalize(number: str, default_country_code: str = "968") -> str:
    """Digits only, with the country code (WhatsApp's format, no "+").
    "+968 9123 4567", "0096891234567" and "91234567" all give "96891234567".
    A BSUID is returned unchanged; anything else unusable gives ""."""
    value = (number or "").strip()
    if is_bsuid(value):
        return value
    digits = re.sub(r"\D", "", value)
    if digits.startswith("00"):
        digits = digits[2:]
    if len(digits) == 8 and default_country_code:          # a local number (Oman: 8 digits)
        digits = default_country_code + digits
    return digits if 8 <= len(digits) <= 15 else ""


def is_mobile(number: str, default_country_code: str = "968") -> bool:
    """Can this number have WhatsApp? Oman: mobiles start with 7 or 9 (landlines with 2).
    Other countries: assumed yes (Meta tells us otherwise when sending)."""
    digits = normalize(number, default_country_code)
    if not digits or is_bsuid(digits):
        return bool(digits)
    if digits.startswith("968") and len(digits) == 11:
        return digits[3] in "79"
    return True


def mask(value: str) -> str:
    """For logs: the last 3 characters only ("96891234567" -> "***567")."""
    value = value or ""
    return "***" + value[-3:] if len(value) > 3 else "***"
