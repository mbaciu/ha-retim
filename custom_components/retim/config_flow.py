"""Config flow: e-mail + password of the RETIM "Contul meu" account (checked live)."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from aiohttp import CookieJar
import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_create_clientsession

from .api import RetimAuthError, RetimClient, RetimError
from .const import CONF_BASE_URL, CONF_EMAIL, CONF_PASSWORD, DOMAIN

SCHEMA = vol.Schema({vol.Required(CONF_EMAIL): str, vol.Required(CONF_PASSWORD): str})


class RetimConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return RetimOptionsFlow()

    async def _check(self, email: str, password: str) -> dict[str, str]:
        session = async_create_clientsession(self.hass, cookie_jar=CookieJar())
        try:
            await RetimClient(session, email, password).fetch()
        except RetimAuthError as err:
            self._auth_message = str(err)
            return {"base": "invalid_auth"}
        except RetimError:
            return {"base": "cannot_connect"}
        finally:
            await session.close()
        return {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        self._auth_message = ""
        if user_input is not None:
            email = user_input[CONF_EMAIL].strip().lower()
            await self.async_set_unique_id(email)
            self._abort_if_unique_id_configured()
            errors = await self._check(email, user_input[CONF_PASSWORD])
            if not errors:
                return self.async_create_entry(
                    title=f"RETIM ({email})", data={CONF_EMAIL: email, CONF_PASSWORD: user_input[CONF_PASSWORD]}
                )
        return self.async_show_form(
            step_id="user", data_schema=SCHEMA, errors=errors,
            description_placeholders={"detail": self._auth_message},
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        self._auth_message = ""
        entry = self._get_reauth_entry()
        if user_input is not None:
            errors = await self._check(entry.data[CONF_EMAIL], user_input[CONF_PASSWORD])
            if not errors:
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_PASSWORD: user_input[CONF_PASSWORD]}
                )
        return self.async_show_form(
            step_id="reauth_confirm", data_schema=vol.Schema({vol.Required(CONF_PASSWORD): str}),
            errors=errors, description_placeholders={"detail": self._auth_message},
        )


class RetimOptionsFlow(OptionsFlow):
    """Base URL used for the invoice PDF links (defaults to HA's own external/internal URL)."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            url = (user_input.get(CONF_BASE_URL) or "").strip().rstrip("/")
            return self.async_create_entry(data={CONF_BASE_URL: url} if url else {})
        current = self.config_entry.options.get(CONF_BASE_URL, "")
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema({vol.Optional(CONF_BASE_URL, description={"suggested_value": current}): str}),
        )
