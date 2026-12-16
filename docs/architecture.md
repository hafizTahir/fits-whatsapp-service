# Architecture

```
 Meta WhatsApp Cloud API
      |  webhook (signed)              ^  Graph API v26.0
      v                                |
 +------------------- FITS WhatsApp service -------------------+
 |  /webhooks/meta  ->  Messenger  ->  messages, contacts (DB)  |
 |                         |                                    |
 |                     routing: keyword > owner > default       |
 |                         v                                    |
 |                     deliveries (DB) -> Forwarder (signed,    |
 |                                         retried)             |
 |  /v1/...  <- apps send (X-Api-Key)                           |
 |  /admin/api/... + web/  <- dashboard (session cookie)        |
 +---------------------------------------------------------------+
      |  POST <app callback URL> (X-Fits-Signature)
      v
  QMS, voice studio, complaints ...
```

## Parts

| Folder | What |
|---|---|
| `app/meta/` | The Meta Cloud API layer (client, webhook parsing and signature check, phone numbers, errors). Stand-alone; knows nothing of the rest. |
| `app/services/messenger.py` | Sending and receiving: the 24-hour window, STOP/START, routing to apps, statuses. |
| `app/services/delivery.py` | Forwarding events to apps: written to the database first, then sent signed, retried with back-off. |
| `app/api/v1.py` | The API for FITS modules. |
| `app/api/admin.py` | The dashboard's API, with an audit log of every change. |
| `app/models.py` | Tables: `client_apps`, `contacts`, `messages`, `deliveries`, `audit_log`. |
| `web/` | The dashboard (React, Vite, Tailwind), same design as the intake dashboard. |

## Design decisions

- **One number, many modules.** Meta sends every message for a number to one webhook, so one service
  must receive them and pass each to the right module.
- **Nothing is lost.** An event is stored in `deliveries` in the same transaction as the message, then
  forwarded. If an app is down it is retried (5 s, 20 s, 80 s, 5 min, 20 min, then failed, with a Retry
  button in the dashboard).
- **WhatsApp's rules in one place.** Apps never need to know about the 24-hour window: they give a
  text and a template, and the service picks.
- **Database.** SQLite for one machine (WAL mode), PostgreSQL by changing `DATABASE_URL`.
