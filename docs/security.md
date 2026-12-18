# Security

Reviewed and tested 17–18 Dec 2026; see `tests/test_security.py`.

| Check | Result |
|---|---|
| `pip-audit -r requirements.txt` | no known vulnerabilities (FastAPI 0.168 / Starlette 1.10) |
| `npm audit` (web) | 0 vulnerabilities |
| `bandit -r app` | no issues |
| Secret scan of tracked files and git history | none; `.env` and `data/` are git-ignored |

- **Dashboard:** one admin from `.env` (12+ characters required in production); signed, expiring, http-only `SameSite=Strict` cookie; 5 failed sign-ins per address per 15 minutes; audit log.
- **Meta webhooks:** refused unless `X-Hub-Signature-256` matches the app secret; subscribe check needs the verify token.
- **Apps:** hashed API keys, rotatable; an app sees only its own messages; forwarding to apps is HMAC-signed with a timestamp.
- **Responses:** Content-Security-Policy, X-Frame-Options, nosniff, Referrer-Policy, Permissions-Policy, HSTS in production; requests over 1 MB refused; unknown API paths answer 404; static files cannot leave `web/dist`.
- **Known limits:** sign-in limit is in memory (one process); callback URLs are admin-set and not restricted to outside addresses.
