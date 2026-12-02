"""Config and options flows for Project Rainbow."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

from . import ipp
from .const import (
    CONF_FORMAT_OVERRIDE,
    CONF_FORMATS,
    CONF_MEDIA,
    CONF_MESSAGE_SOURCE,
    CONF_MODEL,
    CONF_NAME_ON_POSTER,
    CONF_NOTIFY,
    CONF_QUALITY,
    CONF_URI,
    DEFAULT_MESSAGE_SOURCE,
    DEFAULT_NOTIFY,
    DEFAULT_QUALITY,
    DOMAIN,
    FORMAT_AUTO,
    MESSAGE_SOURCES,
    QUALITY_OPTIONS,
)
from .encoders import SUPPORTED_FORMATS, choose_format

_LOGGER = logging.getLogger(__name__)


class CannotConnect(Exception):
    """The printer did not answer Get-Printer-Attributes."""


class RainbowConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add a printer, by discovery or by address."""

    VERSION = 1

    def __init__(self) -> None:
        self._uri: str | None = None
        self._info: ipp.PrinterInfo | None = None

    async def _async_fetch(self, uri: str) -> ipp.PrinterInfo:
        session = async_get_clientsession(self.hass)
        try:
            resp = await ipp.async_send(session, uri, ipp.get_printer_attributes_request(uri),
                                        timeout=15)
        except ipp.IppError as err:
            raise CannotConnect(str(err)) from err
        if not resp.ok:
            raise CannotConnect(f"IPP status 0x{resp.status:04x}")
        return ipp.PrinterInfo.from_response(resp)

    def _create(self) -> ConfigFlowResult:
        assert self._uri is not None and self._info is not None
        return self.async_create_entry(
            title=self._info.make_and_model,
            data={
                CONF_URI: self._uri,
                CONF_MODEL: self._info.make_and_model,
                CONF_FORMATS: self._info.formats,
                CONF_MEDIA: self._info.media_default,
            },
        )

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                uri = ipp.normalise_uri(user_input[CONF_URI])
            except ValueError:
                errors[CONF_URI] = "invalid_uri"
            else:
                try:
                    info = await self._async_fetch(uri)
                except CannotConnect as err:
                    _LOGGER.debug("Cannot connect to %s: %s", uri, err)
                    errors["base"] = "cannot_connect"
                else:
                    if choose_format(info.formats) is None:
                        return self.async_abort(reason="unsupported_printer")
                    await self.async_set_unique_id(info.uuid or uri)
                    self._abort_if_unique_id_configured(updates={CONF_URI: uri})
                    self._uri, self._info = uri, info
                    return self._create()
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({vol.Required(CONF_URI): str}),
            errors=errors,
        )

    async def async_step_zeroconf(self, discovery_info: ZeroconfServiceInfo) -> ConfigFlowResult:
        props = discovery_info.properties
        scheme = "ipps" if discovery_info.type.startswith("_ipps.") else "ipp"
        path = str(props.get("rp", "ipp/print")).lstrip("/")
        uri = f"{scheme}://{discovery_info.host}:{discovery_info.port or 631}/{path}"
        uuid = props.get("UUID") or props.get("uuid")

        if uuid:
            await self.async_set_unique_id(str(uuid).lower())
            self._abort_if_unique_id_configured(updates={CONF_URI: uri})

        try:
            info = await self._async_fetch(uri)
        except CannotConnect:
            return self.async_abort(reason="cannot_connect")
        if choose_format(info.formats) is None:
            return self.async_abort(reason="unsupported_printer")
        if not uuid:
            await self.async_set_unique_id(info.uuid or uri)
            self._abort_if_unique_id_configured(updates={CONF_URI: uri})

        self._uri, self._info = uri, info
        self.context["title_placeholders"] = {"name": info.make_and_model}
        return await self.async_step_zeroconf_confirm()

    async def async_step_zeroconf_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        assert self._info is not None
        if user_input is not None:
            return self._create()
        return self.async_show_form(
            step_id="zeroconf_confirm",
            description_placeholders={
                "name": self._info.make_and_model,
                "format": choose_format(self._info.formats) or "",
            },
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return RainbowOptionsFlow()


class RainbowOptionsFlow(OptionsFlow):
    """Quality, notifications, greeting name and format override."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            if not user_input.get(CONF_NAME_ON_POSTER):
                user_input.pop(CONF_NAME_ON_POSTER, None)
            return self.async_create_entry(data=user_input)

        options = self.config_entry.options
        formats = [f for f in SUPPORTED_FORMATS if f in self.config_entry.data.get(CONF_FORMATS, [])]
        schema = vol.Schema({
            vol.Required(CONF_QUALITY, default=options.get(CONF_QUALITY, DEFAULT_QUALITY)):
                selector.SelectSelector(selector.SelectSelectorConfig(
                    options=list(QUALITY_OPTIONS), translation_key=CONF_QUALITY,
                    mode=selector.SelectSelectorMode.DROPDOWN)),
            vol.Required(CONF_MESSAGE_SOURCE,
                         default=options.get(CONF_MESSAGE_SOURCE, DEFAULT_MESSAGE_SOURCE)):
                selector.SelectSelector(selector.SelectSelectorConfig(
                    options=MESSAGE_SOURCES, translation_key=CONF_MESSAGE_SOURCE,
                    mode=selector.SelectSelectorMode.DROPDOWN)),
            vol.Required(CONF_NOTIFY, default=options.get(CONF_NOTIFY, DEFAULT_NOTIFY)): bool,
            vol.Optional(CONF_NAME_ON_POSTER,
                         description={"suggested_value": options.get(CONF_NAME_ON_POSTER)}): str,
            vol.Required(CONF_FORMAT_OVERRIDE,
                         default=options.get(CONF_FORMAT_OVERRIDE, FORMAT_AUTO)):
                selector.SelectSelector(selector.SelectSelectorConfig(
                    options=[FORMAT_AUTO, *formats],
                    mode=selector.SelectSelectorMode.DROPDOWN)),
        })
        return self.async_show_form(step_id="init", data_schema=schema)
