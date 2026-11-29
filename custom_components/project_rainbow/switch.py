"""Weekly print on/off."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import RainbowConfigEntry
from .entity import RainbowEntity


async def async_setup_entry(hass: HomeAssistant, entry: RainbowConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities([WeeklyPrintSwitch(entry.runtime_data, "weekly_print")])


class WeeklyPrintSwitch(RainbowEntity, SwitchEntity, RestoreEntity):
    """Whether the scheduled weekly print happens."""

    _attr_icon = "mdi:calendar-sync"
    _attr_entity_category = EntityCategory.CONFIG

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) is not None and last.state in ("on", "off"):
            self.printer.enabled = last.state == "on"

    @property
    def is_on(self) -> bool:
        return self.printer.enabled

    async def async_turn_on(self, **kwargs: Any) -> None:
        self.printer.enabled = True
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.printer.enabled = False
        self.async_write_ha_state()
