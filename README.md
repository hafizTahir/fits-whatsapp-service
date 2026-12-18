# FITS WhatsApp service

One WhatsApp number shared by every FITS module (Queue Management, the voice studio, complaints,
surveys). It talks to Meta's WhatsApp Cloud API; the modules talk to it.

- **Apps send** through one small API (`/v1/messages`): text while the customer's 24-hour window is
  open, an approved template otherwise. WhatsApp's rules (window, STOP, templates) are handled here once.
- **Incoming messages go to the right app**: by keyword ("queue ..."), else the app that owns the chat,
  else the default app. They are forwarded signed, and retried until the app answers.
- **Dashboard**: connection to Meta, conversations with delivery ticks and replies by a person, apps
  and their keys, forwarded events, templates, audit log.

## Run it

```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
copy .env.example .env        (then fill it in)
.venv\Scripts\uvicorn app.main:app --port 8095
```

Dashboard: http://localhost:8095 (the built `web/dist`). To change the dashboard:
`cd web && npm install && npm run build` (or `npm run dev` on port 5175).

Tests: `.venv\Scripts\pytest -q` (Meta and the apps are simulated; nothing is sent).

## Docs

- [Architecture](docs/architecture.md)
- [API for FITS modules](docs/api.md)
- [Connecting Meta](docs/setup-meta.md)
- [Operations: logging, health, troubleshooting](docs/operations.md)
- [Security: controls, scans, known limits](docs/security.md)
