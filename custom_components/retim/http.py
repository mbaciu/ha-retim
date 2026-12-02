"""Serves invoice PDFs from the portal through Home Assistant (auth or signed link)."""
from __future__ import annotations

from http import HTTPStatus

from aiohttp import web

from homeassistant.components.http import HomeAssistantView

from .api import RetimError
from .const import DOMAIN


class RetimInvoiceView(HomeAssistantView):
    url = "/api/retim/{entry_id}/invoice/{invoice_id}"
    name = "api:retim:invoice"
    requires_auth = True

    async def get(self, request: web.Request, entry_id: str, invoice_id: str) -> web.Response:
        hass = request.app["hass"]
        entry = hass.config_entries.async_get_entry(entry_id)
        if entry is None or entry.domain != DOMAIN or not hasattr(entry, "runtime_data"):
            return web.Response(status=HTTPStatus.NOT_FOUND)
        coordinator = entry.runtime_data
        try:
            pdf = await coordinator.async_get_pdf(invoice_id)
        except KeyError:
            return web.Response(status=HTTPStatus.NOT_FOUND)
        except RetimError as err:
            return web.Response(status=HTTPStatus.BAD_GATEWAY, text=str(err))
        number = next((i.number for i in coordinator.data.invoices if str(i.id) == invoice_id), invoice_id)
        return web.Response(
            body=pdf, content_type="application/pdf",
            headers={"Content-Disposition": f'inline; filename="RETIM-{number}.pdf"',
                     "Cache-Control": "private, max-age=86400"},
        )
