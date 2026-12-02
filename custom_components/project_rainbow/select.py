"""Print day and page type."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import RainbowConfigEntry
from .const import DAYS
from .entity import RainbowEntity
from .pages import WEEKLY_PAGE_TYPES


async def async_setup_entry(hass: HomeAssistant, entry: RainbowConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    printer = entry.runtime_data
    async_add_entities([PrintDay(printer, "print_day"), PageType(printer, "page_type")])


class PrintDay(RainbowEntity, SelectEntity, RestoreEntity):
    """Which day the weekly page prints (Monday by default, naturally)."""

    _attr_icon = "mdi:calendar-week"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_options = DAYS

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) is not None and last.state in DAYS:
            self.printer.print_day = last.state

    @property
    def current_option(self) -> str:
        return self.printer.print_day

    async def async_select_option(self, option: str) -> None:
        self.printer.print_day = option
        self.async_write_ha_state()


class PageType(RainbowEntity, SelectEntity, RestoreEntity):
    """What Print now and the weekly schedule print: the poster or a test page.

    Purge pages are deliberately not offered here; they have their own buttons.
    """

    _attr_icon = "mdi:file-document-outline"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_options = WEEKLY_PAGE_TYPES

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last is not None and last.state in WEEKLY_PAGE_TYPES:  # 0.2.0 purge values fall back
            self.printer.page_type = last.state

    @property
    def current_option(self) -> str:
        return self.printer.page_type

    async def async_select_option(self, option: str) -> None:
        self.printer.page_type = option
        self.printer.async_notify_listeners()  # refreshes the preview
