"""RETIM (waste collection, Timiș / Arad): invoices, payments and amount to pay from "Contul meu"."""
from __future__ import annotations

from aiohttp import CookieJar

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_create_clientsession

from .api import RetimClient
from .const import CONF_EMAIL, CONF_PASSWORD, DOMAIN
from .coordinator import RetimCoordinator
from .http import RetimInvoiceView

PLATFORMS = [Platform.SENSOR, Platform.BINARY_SENSOR]

type RetimConfigEntry = ConfigEntry[RetimCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: RetimConfigEntry) -> bool:
    if not hass.data.get(f"{DOMAIN}_view"):
        hass.http.register_view(RetimInvoiceView())
        hass.data[f"{DOMAIN}_view"] = True
    session = async_create_clientsession(hass, cookie_jar=CookieJar())
    client = RetimClient(session, entry.data[CONF_EMAIL], entry.data[CONF_PASSWORD])
    coordinator = RetimCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_options_updated))
    return True


async def _options_updated(hass: HomeAssistant, entry: RetimConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: RetimConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
