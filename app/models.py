"""Tables. Times are milliseconds since 1970 (UTC), as integers."""

from __future__ import annotations

from sqlalchemy import BigInteger, Boolean, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base, now_ms


class ClientApp(Base):
    """A FITS module that uses the number (qms, voice-studio, complaints ...)."""
    __tablename__ = "client_apps"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(40), unique=True)          # slug: qms
    display_name: Mapped[str] = mapped_column(String(80), default="")
    callback_url: Mapped[str] = mapped_column(String(500), default="")   # where inbound messages and statuses go
    key_hash: Mapped[str] = mapped_column(String(64))                    # sha256 of the API key
    key_prefix: Mapped[str] = mapped_column(String(12))                  # shown in the dashboard
    signing_secret: Mapped[str] = mapped_column(String(80))              # signs what we forward to the app
    keywords: Mapped[str] = mapped_column(String(300), default="")       # "queue, طابور": messages starting with these go here
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)     # gets messages no other app claims
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_ms: Mapped[int] = mapped_column(BigInteger, default=now_ms)

    def keyword_list(self) -> list[str]:
        return [k.strip().lower() for k in self.keywords.split(",") if k.strip()]


class Contact(Base):
    """A WhatsApp user: phone number, or business-scoped user ID for users with a username."""
    __tablename__ = "contacts"
    id: Mapped[str] = mapped_column(String(160), primary_key=True)
    phone: Mapped[str] = mapped_column(String(20), default="")
    user_id: Mapped[str] = mapped_column(String(160), default="")
    name: Mapped[str] = mapped_column(String(120), default="")
    last_in_ms: Mapped[int | None] = mapped_column(BigInteger, nullable=True)    # opens the 24-hour window
    last_ms: Mapped[int] = mapped_column(BigInteger, default=now_ms)
    opted_out: Mapped[bool] = mapped_column(Boolean, default=False)
    owner_app_id: Mapped[int | None] = mapped_column(ForeignKey("client_apps.id"), nullable=True)
    owner_until_ms: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    unread: Mapped[int] = mapped_column(Integer, default=0)


class Message(Base):
    __tablename__ = "messages"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    wa_id: Mapped[str] = mapped_column(String(160), default="", index=True)
    contact_id: Mapped[str] = mapped_column(ForeignKey("contacts.id"))
    direction: Mapped[str] = mapped_column(String(3))                    # in | out
    kind: Mapped[str] = mapped_column(String(80), default="text")       # text | template:<name> | image ...
    body: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(16), default="")         # sent delivered read failed | received
    error: Mapped[str] = mapped_column(String(300), default="")
    error_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    app_id: Mapped[int | None] = mapped_column(ForeignKey("client_apps.id"), nullable=True)
    purpose: Mapped[str] = mapped_column(String(40), default="")        # the app's own label: queue_called ...
    ref: Mapped[str] = mapped_column(String(80), default="")            # the app's own reference: ticket A-17
    created_ms: Mapped[int] = mapped_column(BigInteger, default=now_ms)
    updated_ms: Mapped[int] = mapped_column(BigInteger, default=now_ms)

    __table_args__ = (Index("ix_messages_contact", "contact_id", "id"),)


class Delivery(Base):
    """An event forwarded to a client app (retried until it answers 2xx)."""
    __tablename__ = "deliveries"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    app_id: Mapped[int] = mapped_column(ForeignKey("client_apps.id"))
    event: Mapped[str] = mapped_column(String(40))                       # message.received | message.status
    payload: Mapped[str] = mapped_column(Text)                           # JSON
    status: Mapped[str] = mapped_column(String(12), default="pending")   # pending | delivered | failed
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_ms: Mapped[int] = mapped_column(BigInteger, default=now_ms)
    last_error: Mapped[str] = mapped_column(String(300), default="")
    created_ms: Mapped[int] = mapped_column(BigInteger, default=now_ms)
    done_ms: Mapped[int | None] = mapped_column(BigInteger, nullable=True)

    __table_args__ = (Index("ix_deliveries_due", "status", "next_ms"),)


class AuditLog(Base):
    """Who changed what in the dashboard (apps, keys, manual messages)."""
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    actor: Mapped[str] = mapped_column(String(80))
    action: Mapped[str] = mapped_column(String(60))
    detail: Mapped[str] = mapped_column(String(500), default="")
    at_ms: Mapped[int] = mapped_column(BigInteger, default=now_ms)
