"""Time of day for the weekly print."""

from __future__ import annotations

from datetime import time

from homeassistant.components.time import TimeEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import RainbowConfigEntry
from .entity import RainbowEntity


async def async_setup_entry(hass: HomeAssistant, entry: RainbowConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities([PrintTime(entry.runtime_data, "print_time")])


class PrintTime(RainbowEntity, TimeEntity, RestoreEntity):
    """When the weekly poster prints."""

    _attr_icon = "mdi:clock-outline"
    _attr_entity_category = EntityCategory.CONFIG

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) is not None:
            try:
                self.printer.print_time = time.fromisoformat(last.state)
            except ValueError:
                pass

    @property
    def native_value(self) -> time:
        return self.printer.print_time

    async def async_set_value(self, value: time) -> None:
        self.printer.print_time = value.replace(second=0, microsecond=0)
        self.async_write_ha_state()
