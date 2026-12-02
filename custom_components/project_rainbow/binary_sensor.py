"""Problem sensor: on when the last submission failed."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import RainbowConfigEntry
from .entity import RainbowEntity


async def async_setup_entry(hass: HomeAssistant, entry: RainbowConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities([ProblemSensor(entry.runtime_data, "problem")])


class ProblemSensor(RainbowEntity, BinarySensorEntity):
    """On when the last print (or test job) was not accepted."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def is_on(self) -> bool:
        return self.printer.problem

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        result = self.printer.last_result
        if result is None:
            return {}
        return {
            "last_attempt": result.when.isoformat(),
            "trigger": result.trigger,
            "page": result.page,
            "dry_run": result.dry_run,
            "error": result.error,
        }
