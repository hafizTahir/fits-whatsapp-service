"""What comes in from WhatsApp, and what we get back when sending."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Contact:
    """A WhatsApp user. `id` is what to reply to: their phone number when WhatsApp
    shares it, else their business-scoped user ID (users with a username)."""
    id: str
    phone: str = ""          # "" when the user hides their number behind a username
    user_id: str = ""        # business-scoped user ID (BSUID), when Meta sends one
    name: str = ""           # their WhatsApp profile name
    username: str = ""


@dataclass(frozen=True)
class InboundMessage:
    message_id: str
    contact: Contact
    type: str                # text, button, interactive, image, audio, location, ... or "unsupported"
    text: str                # what to treat as the user's words ("" for media without a caption)
    timestamp: int           # seconds since 1970 (Meta's)
    phone_number_id: str     # which of our numbers received it
    reply_to: str = ""       # the message id they replied to (context), if any
    raw: dict = field(default_factory=dict, repr=False)


@dataclass(frozen=True)
class StatusUpdate:
    """sent -> delivered -> read, or failed (with Meta's error)."""
    message_id: str
    status: str
    recipient: str
    timestamp: int
    error_code: int | None = None
    error: str = ""
    pricing_category: str = ""   # marketing / utility / authentication / service, when Meta says


@dataclass(frozen=True)
class SendResult:
    message_id: str
    to: str
    kind: str                # text / template / read


@dataclass(frozen=True)
class TemplateSpec:
    """A message template to submit to Meta (utility templates are approved within minutes to hours).
    Body placeholders are {{1}}, {{2}} ...; `example` gives one sample value per placeholder."""
    name: str
    language: str
    body: str
    example: tuple[str, ...]
    category: str = "UTILITY"
    footer: str = ""

    def payload(self) -> dict:
        components: list[dict] = [{"type": "BODY", "text": self.body,
                                   **({"example": {"body_text": [list(self.example)]}} if self.example else {})}]
        if self.footer:
            components.append({"type": "FOOTER", "text": self.footer})
        return {"name": self.name, "language": self.language, "category": self.category,
                "parameter_format": "POSITIONAL", "components": components}
