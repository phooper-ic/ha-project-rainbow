"""Print now, test job and purge (maintenance) buttons."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import RainbowConfigEntry
from .entity import RainbowEntity
from .pages import PURGE_PAGE_TYPES
from .printer import RainbowPrinter

PARALLEL_UPDATES = 1


async def async_setup_entry(hass: HomeAssistant, entry: RainbowConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    printer = entry.runtime_data
    async_add_entities([
        PrintNowButton(printer, "print_now"),
        TestJobButton(printer, "test_job"),
        *(PurgeButton(printer, kind) for kind in PURGE_PAGE_TYPES),
    ])


class PrintNowButton(RainbowEntity, ButtonEntity):
    """Print the selected weekly page (poster or test page) once."""

    _attr_icon = "mdi:printer"

    async def async_press(self) -> None:
        await self.printer.async_print()


class TestJobButton(RainbowEntity, ButtonEntity):
    """Ask the printer to validate the job, without printing."""

    _attr_icon = "mdi:printer-check"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    async def async_press(self) -> None:
        await self.printer.async_print(dry_run=True)


class PurgeButton(RainbowEntity, ButtonEntity):
    """Print one purge page: manual maintenance for a streaky channel. Uses a lot of ink."""

    _attr_icon = "mdi:invert-colors"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, printer: RainbowPrinter, kind: str) -> None:
        super().__init__(printer, kind)
        self._kind = kind

    async def async_press(self) -> None:
        await self.printer.async_print(page=self._kind)
