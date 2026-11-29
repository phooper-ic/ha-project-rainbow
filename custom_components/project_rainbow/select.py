"""Day of the week for the weekly print."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import RainbowConfigEntry
from .const import DAYS
from .entity import RainbowEntity


async def async_setup_entry(hass: HomeAssistant, entry: RainbowConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities([PrintDay(entry.runtime_data, "print_day")])


class PrintDay(RainbowEntity, SelectEntity, RestoreEntity):
    """Which day the weekly poster prints (Monday by default, naturally)."""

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
