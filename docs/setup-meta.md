# Connecting Meta

1. **Business portfolio** at business.facebook.com in the company's name, with the company card under
   Billing.
2. **App**: developers.facebook.com → My Apps → Create app → *Business* → add **WhatsApp**.
3. **Number**: WhatsApp → API Setup → Add phone number. A number cannot be on the WhatsApp Business
   phone app and the API at the same time. Verify it by SMS or voice call.
4. **Permanent token**: Business settings → Users → System users → Add (admin) → assign the app and the
   WhatsApp account → Generate token with `whatsapp_business_messaging` and `whatsapp_business_management`.
5. **.env** (secrets: paste them only there):
   `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_BUSINESS_ACCOUNT_ID` (API Setup page),
   `WHATSAPP_APP_SECRET` (App settings → Basic), `WHATSAPP_VERIFY_TOKEN` (any long random text). Restart.
6. **Webhook**: WhatsApp → Configuration → callback URL `https://<public host>/webhooks/meta`, verify token
   = `WHATSAPP_VERIFY_TOKEN` → Verify and save → subscribe to **messages**.
7. **Test**: dashboard → Overview → Send test (Meta's own `hello_world` template).

Costs (Oman, Meta's rate card from 1 Oct 2026): utility templates and service replies about USD 0.025
each (about 10 baisa); the first 1,000 service replies a month are free; marketing about USD 0.034.
