"""WhatsApp Cloud API (Meta) -- a small, self-contained package.

The Meta Cloud API layer of the FITS WhatsApp service. It knows nothing of the service around it:
that needs WhatsApp (it only needs httpx, and FastAPI for the webhook router).

    from app.meta import WhatsAppConfig, WhatsAppClient, webhook_router

    config = WhatsAppConfig.from_env()                 # WHATSAPP_* environment variables
    client = WhatsAppClient(config)
    await client.send_text("96891234567", "Hello")    # inside the 24-hour customer window
    await client.send_template("96891234567", "booking_confirmation", "en", ["Sea Breeze", "table", "RES-4"])

    app.include_router(webhook_router(config, handler))  # handler.on_message / handler.on_status

What WhatsApp allows (Meta's rules, enforced by Meta, explained here so callers
of this package choose the right call):
- A business may send free-form messages (send_text) only within 24 hours of the
  customer's last message to it (the "customer service window").
- Outside that window, and for anything the business starts (confirmations,
  summaries), only pre-approved templates may be sent (send_template).
- Users may hide their phone number behind a username (2026): they are then known
  only by a business-scoped user ID (BSUID), which this package accepts wherever
  a phone number is accepted.
"""

from .client import WhatsAppClient
from .config import WhatsAppConfig
from .errors import WhatsAppError
from .models import Contact, InboundMessage, SendResult, StatusUpdate, TemplateSpec
from .phones import is_bsuid, mask, normalize
from .router import WhatsAppHandler, webhook_router
from .webhook import parse_payload, signature_ok

__all__ = [
    "Contact", "InboundMessage", "SendResult", "StatusUpdate", "TemplateSpec", "WhatsAppClient",
    "WhatsAppConfig", "WhatsAppError", "WhatsAppHandler", "is_bsuid", "mask", "normalize",
    "parse_payload", "signature_ok", "webhook_router",
]
