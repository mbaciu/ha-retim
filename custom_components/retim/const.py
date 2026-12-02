"""Constants for the RETIM integration."""
from datetime import timedelta

DOMAIN = "retim"
API_BASE = "https://cp.retim.ro"
PORTAL_URL = "https://retim.ro/contul-meu/"
PAY_URL = "https://retim.ro/contul-meu/#/invoices"
PAYMENTS_URL = "https://retim.ro/contul-meu/#/payments"
CURRENCY = "RON"
SCAN_INTERVAL = timedelta(hours=6)
CONF_EMAIL = "email"
CONF_PASSWORD = "password"
CONF_BASE_URL = "link_base_url"

# PDF links: HA view + signed (time-limited) URLs, so a phone notification or a dashboard
# button can open the invoice without a separate login.
INVOICE_VIEW_URL = "/api/retim/{entry_id}/invoice/{invoice_id}"
SIGNED_URL_TTL = timedelta(days=30)
SIGNED_URL_RENEW = timedelta(days=7)

EVENT_NEW_INVOICE = "retim_new_invoice"
EVENT_NEW_PAYMENT = "retim_new_payment"
