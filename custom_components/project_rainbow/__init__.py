"""Project Rainbow: a weekly cheerful poster that keeps inkjet nozzles clear."""

from __future__ import annotations

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .const import ATTR_CONFIG_ENTRY_ID, ATTR_DRY_RUN, ATTR_MESSAGE, ATTR_PAGE, DOMAIN, SERVICE_PRINT
from .pages import PAGE_TYPES
from .printer import RainbowPrinter

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.IMAGE,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.TIME,
]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

PRINT_SCHEMA = vol.Schema({
    vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
    vol.Optional(ATTR_MESSAGE): vol.All(cv.string, vol.Length(min=1, max=200)),
    vol.Optional(ATTR_DRY_RUN, default=False): cv.boolean,
    vol.Optional(ATTR_PAGE): vol.In(PAGE_TYPES),
})

type RainbowConfigEntry = ConfigEntry[RainbowPrinter]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the print action."""

    async def _print(call: ServiceCall) -> ServiceResponse:
        entries = [e for e in hass.config_entries.async_entries(DOMAIN)
                   if e.state is ConfigEntryState.LOADED]
        entry_id = call.data.get(ATTR_CONFIG_ENTRY_ID)
        if entry_id:
            entries = [e for e in entries if e.entry_id == entry_id]
        if not entries:
            raise ServiceValidationError("No loaded Project Rainbow printer matches")
        if len(entries) > 1:
            raise ServiceValidationError(
                "More than one Project Rainbow printer: choose one with config_entry_id")
        printer: RainbowPrinter = entries[0].runtime_data
        result = await printer.async_print(
            message=call.data.get(ATTR_MESSAGE), dry_run=call.data[ATTR_DRY_RUN],
            page=call.data.get(ATTR_PAGE))
        return {"job_id": result.job_id, "message": result.message, "page": result.page,
                "dry_run": result.dry_run}

    hass.services.async_register(DOMAIN, SERVICE_PRINT, _print, schema=PRINT_SCHEMA,
                                 supports_response=SupportsResponse.OPTIONAL)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: RainbowConfigEntry) -> bool:
    """Set up one printer."""
    printer = RainbowPrinter(hass, entry)
    entry.runtime_data = printer
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    printer.async_start()
    entry.async_on_unload(printer.async_stop)
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: RainbowConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_options_updated(hass: HomeAssistant, entry: RainbowConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)
