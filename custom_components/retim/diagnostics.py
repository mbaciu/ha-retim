"""Diagnostics (credentials and personal data redacted)."""
from __future__ import annotations

from homeassistant.components.diagnostics import async_redact_data

from .const import CONF_EMAIL, CONF_PASSWORD

REDACT = {CONF_EMAIL, CONF_PASSWORD, "name", "address", "addresses", "contactName", "contactEmail",
          "phoneMobile", "phoneLocal", "custAccount", "email", "phone", "reference"}


async def async_get_config_entry_diagnostics(hass, entry):
    d = entry.runtime_data.data
    return {
        "entry": async_redact_data(dict(entry.data), REDACT),
        "invoices": [i.as_dict(lines=True) for i in d.invoices],
        "payments": [async_redact_data(p.as_dict(), REDACT) for p in d.payments],
        "customer": async_redact_data(d.customer or {}, REDACT),
        "settings": d.settings,
    }
