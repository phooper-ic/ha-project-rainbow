"""Last successful print."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import RestoreSensor, SensorDeviceClass
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import RainbowConfigEntry
from .entity import RainbowEntity


async def async_setup_entry(hass: HomeAssistant, entry: RainbowConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities([LastPrintSensor(entry.runtime_data, "last_print")])


class LastPrintSensor(RainbowEntity, RestoreSensor):
    """When the printer last accepted a page, and what it was."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:party-popper"

    def __init__(self, printer, key: str) -> None:
        super().__init__(printer, key)
        self._restored: datetime | None = None
        self._restored_attrs: dict[str, Any] = {}

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (last := await self.async_get_last_sensor_data()) is not None:
            value = last.native_value
            self._restored = value if isinstance(value, datetime) else None
        if (state := await self.async_get_last_state()) is not None:
            self._restored_attrs = {k: state.attributes.get(k) for k in ("message", "page", "job_id")}

    @property
    def native_value(self) -> datetime | None:
        result = self.printer.last_success
        return result.when if result else self._restored

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        result = self.printer.last_success
        if result is None:
            return self._restored_attrs
        return {"message": result.message, "page": result.page, "job_id": result.job_id}
