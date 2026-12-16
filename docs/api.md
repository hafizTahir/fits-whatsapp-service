# API for FITS modules

Base URL: where the service runs, e.g. `http://localhost:8095`. Every call carries the app's key:
`X-Api-Key: fwa_...` (create the app in the dashboard → Apps; the key is shown once).

## Send a message

`POST /v1/messages`

```json
{
  "to": "96891234567",
  "text": "Your turn: ticket A-17, counter 4.",
  "template": {"name": "queue_called", "language": "en", "params": ["A-17", "4"]},
  "purpose": "queue_called",
  "ref": "A-17"
}
```

- `to`: a phone number (`91234567`, `+968 9123 4567` and `0096891234567` all work) or a WhatsApp user ID.
- Give `text`, `template`, or both. With both, the text is sent while the customer's 24-hour window is
  open, the template otherwise.
- `purpose` and `ref`: your own labels, returned with delivery statuses.

Answers: `201` with `{id, message_id, kind, status}`; `409` with `{code}` when WhatsApp's rules refuse it
(`needs_template`, `opted_out`, `bad_number`, `empty`); `502` when Meta refused it (`meta_code`).

## Other calls

| Call | What |
|---|---|
| `GET /v1/me` | Your app's name and keywords |
| `GET /v1/messages/{id}` | A message you sent, with its status |
| `GET /v1/contacts/{number}` | `window_open`, `opted_out`, `owned_by_you` |
| `POST /v1/contacts/{number}/claim` | Route this customer's next replies to you (for 24 hours) |
| `GET /v1/templates` | Templates at Meta and their approval status |
| `POST /v1/templates` | Submit a template: `{name, language, body, example[], category}` |

## What the service sends you

`POST` to your callback URL, JSON body, headers:

| Header | |
|---|---|
| `X-Fits-Event` | `message.received` or `message.status` |
| `X-Fits-Delivery` | delivery id (use it to ignore a repeat) |
| `X-Fits-Timestamp` | seconds since 1970 |
| `X-Fits-Signature` | `sha256=` HMAC-SHA256 of `"<timestamp>.<body>"` with your signing secret |

Check the signature (and refuse anything older than 5 minutes) before trusting the body. In Python:

```python
import hashlib, hmac, time
def verify(secret, timestamp, body: bytes, signature):
    if abs(time.time() - int(timestamp)) > 300:
        return False
    mac = hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(f"sha256={mac}", signature)
```

`message.received`:

```json
{"event": "message.received", "message_id": "wamid...", "contact": {"id": "96891234567", "phone": "96891234567", "name": "Aisha"},
 "type": "text", "text": "queue Nizwa", "timestamp": 1797000000, "reply_to": "", "language": "en"}
```

`message.status`:

```json
{"event": "message.status", "id": 42, "message_id": "wamid...", "status": "read", "contact": "96891234567",
 "ref": "A-17", "purpose": "queue_called", "error_code": null, "error": ""}
```

Answer `2xx` quickly (do the work after answering). Anything else is retried.
