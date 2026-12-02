"""Polls the RETIM portal every few hours; fires events for new invoices and payments."""
from __future__ import annotations

from datetime import datetime
import logging
from typing import Any

from homeassistant.components.http.auth import async_sign_path
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.network import NoURLAvailableError, get_url
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import Invoice, RetimAuthError, RetimClient, RetimData, RetimError
from .const import (
    CONF_BASE_URL, DOMAIN, EVENT_NEW_INVOICE, EVENT_NEW_PAYMENT, INVOICE_VIEW_URL, PAY_URL, SCAN_INTERVAL,
    SIGNED_URL_RENEW, SIGNED_URL_TTL,
)

_LOGGER = logging.getLogger(__name__)


class RetimCoordinator(DataUpdateCoordinator[RetimData]):
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: RetimClient) -> None:
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN, update_interval=SCAN_INTERVAL)
        self.client = client
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}")
        self._known: dict[str, list[str]] | None = None
        self._signed: dict[str, tuple[str, datetime]] = {}
        self._pdf_cache: dict[str, bytes] = {}

    # ---- links -------------------------------------------------------------------------
    def pdf_url(self, invoice: Invoice | None) -> str | None:
        """A signed link to the invoice PDF, renewed weekly (valid 30 days)."""
        if invoice is None or not invoice.has_pdf or invoice.id is None:
            return None
        key = str(invoice.id)
        now = dt_util.utcnow()
        cached = self._signed.get(key)
        if cached and now - cached[1] < SIGNED_URL_RENEW:
            return cached[0]
        path = INVOICE_VIEW_URL.format(entry_id=self.config_entry.entry_id, invoice_id=key)
        url = async_sign_path(self.hass, path, SIGNED_URL_TTL, use_content_user=True)
        # absolute, so a phone notification opens it in the browser (PDF viewer)
        base = self.config_entry.options.get(CONF_BASE_URL)
        if not base:
            try:
                base = get_url(self.hass, prefer_external=True, allow_cloud=False)
            except NoURLAvailableError:
                base = ""
        url = base + url
        self._signed[key] = (url, now)
        return url

    async def async_get_pdf(self, invoice_id: str) -> bytes:
        if invoice_id not in self._pdf_cache:
            if not any(str(i.id) == invoice_id for i in (self.data.invoices if self.data else [])):
                raise KeyError(invoice_id)
            self._pdf_cache[invoice_id] = await self.client.download_invoice(invoice_id)
        return self._pdf_cache[invoice_id]

    # ---- refresh -----------------------------------------------------------------------
    async def _async_update_data(self) -> RetimData:
        try:
            data = await self.client.fetch()
        except RetimAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except RetimError as err:
            raise UpdateFailed(str(err)) from err
        await self._fire_new(data)
        return data

    async def _fire_new(self, data: RetimData) -> None:
        if self._known is None:
            self._known = await self._store.async_load()
        inv_ids = [str(i.id) for i in data.invoices]
        pay_refs = [f"{p.reference}|{p.date}" for p in data.payments]
        if self._known is not None:  # first run ever: just remember what is there
            old_inv, old_pay = set(self._known.get("invoices", [])), set(self._known.get("payments", []))
            for inv in data.invoices:
                if str(inv.id) not in old_inv:
                    self.hass.bus.async_fire(EVENT_NEW_INVOICE, {
                        "entry_id": self.config_entry.entry_id, **inv.as_dict(),
                        "pdf_url": self.pdf_url(inv), "pay_url": PAY_URL,
                    })
            for pay in data.payments:
                if f"{pay.reference}|{pay.date}" not in old_pay:
                    self.hass.bus.async_fire(EVENT_NEW_PAYMENT, {
                        "entry_id": self.config_entry.entry_id, **pay.as_dict(),
                    })
        self._known = {"invoices": inv_ids, "payments": pay_refs}
        await self._store.async_save(self._known)
