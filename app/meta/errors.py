"""Errors from the Cloud API, with Meta's code kept so callers can act on it."""

from __future__ import annotations

#: Meta error codes worth naming (https://developers.facebook.com/documentation/business-messaging/whatsapp/support/error-codes).
OUTSIDE_WINDOW = 131047        # more than 24 hours since the customer's last message: use a template
NOT_ON_WHATSAPP = 131026       # undeliverable (not a WhatsApp user, old app, or blocked the business)
RATE_LIMITED = (4, 80007, 130429, 131048, 131056)
TEMPLATE_PROBLEM = range(132000, 133000)
TOKEN_PROBLEM = (190,)

_HINTS = {
    OUTSIDE_WINDOW: "the customer has not written in the last 24 hours: only a template can be sent",
    NOT_ON_WHATSAPP: "this number cannot receive WhatsApp messages",
    190: "the access token is wrong or has expired (WHATSAPP_ACCESS_TOKEN)",
    131030: "in test mode, only numbers on the app's allowed list can receive messages",
    132001: "the template does not exist in that language (or is not approved yet)",
    132000: "the number of template parameters does not match the template",
    132018: "template parameters cannot contain new lines, tabs or more than 4 spaces",
}


class WhatsAppError(RuntimeError):
    def __init__(self, message: str, code: int | None = None, status: int | None = None, details: str = ""):
        self.code, self.status, self.details = code, status, details
        hint = _HINTS.get(code or 0, "")
        super().__init__(f"{message}{f' ({hint})' if hint else ''}" + (f" [code {code}]" if code else ""))

    @property
    def retryable(self) -> bool:
        return (self.code in RATE_LIMITED) or (self.status is not None and self.status >= 500)

    @property
    def needs_template(self) -> bool:
        return self.code == OUTSIDE_WINDOW
