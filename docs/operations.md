# Operations

## Logging

One line per event on standard output, `LOG_FORMAT=text` (readable) or `json` (for a log collector).
Every line carries the request id (`X-Request-Id`, also returned in the response). Logged: each API
request (method, path, status, time), each message in and out (masked number `***567`, app, kind,
status, Meta error code), each forwarded event and every retry. Never logged: message text, keys,
tokens, secrets.

## Health

- `GET /health`: the process is up.
- `GET /health/ready`: the database answers (`503` otherwise), and whether sending and receiving are set up.

## Troubleshooting

| You see | Do |
|---|---|
| Overview: *Not set up* | Fill the `WHATSAPP_*` settings named under *Missing settings*, restart |
| Meta's webhook check fails | `WHATSAPP_VERIFY_TOKEN` must equal the token typed in Meta; the URL must be public HTTPS |
| `401 bad signature` in the log | `WHATSAPP_APP_SECRET` is not the app's secret |
| Message failed, code 131047 | More than 24 hours since the customer wrote: send a template |
| Message failed, code 131026 | The number is not on WhatsApp |
| Message failed, code 132001 | The template does not exist in that language or is not approved yet |
| Deliveries failed | The app's callback URL is down or answers an error: fix it, then Retry |
