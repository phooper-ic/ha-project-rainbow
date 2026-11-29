"""Print now / test job buttons."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import RainbowConfigEntry
from .entity import RainbowEntity

PARALLEL_UPDATES = 1


async def async_setup_entry(hass: HomeAssistant, entry: RainbowConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    printer = entry.runtime_data
    async_add_entities([PrintNowButton(printer, "print_now"), TestJobButton(printer, "test_job")])


class PrintNowButton(RainbowEntity, ButtonEntity):
    """Print this week's poster once."""

    _attr_icon = "mdi:printer"

    async def async_press(self) -> None:
        await self.printer.async_print()


class TestJobButton(RainbowEntity, ButtonEntity):
    """Ask the printer to validate the job, without printing."""

    _attr_icon = "mdi:printer-check"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    async def async_press(self) -> None:
        await self.printer.async_print(dry_run=True)
