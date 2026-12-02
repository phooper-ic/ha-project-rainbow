"""This week's poster as an image entity, for previewing without paper."""

from __future__ import annotations

from homeassistant.components.image import ImageEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import RainbowConfigEntry
from .entity import RainbowEntity
from .printer import RainbowPrinter


async def async_setup_entry(hass: HomeAssistant, entry: RainbowConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities([PosterPreview(hass, entry.runtime_data, "poster_preview")])


class PosterPreview(RainbowEntity, ImageEntity):
    """The page that would print now (rendered at low resolution)."""

    _attr_content_type = "image/jpeg"

    def __init__(self, hass: HomeAssistant, printer: RainbowPrinter, key: str) -> None:
        RainbowEntity.__init__(self, printer, key)
        ImageEntity.__init__(self, hass)
        self._cache: tuple[object, bytes] | None = None
        self._attr_image_last_updated = dt_util.utcnow()

    def _cache_key(self) -> object:
        today = dt_util.now().date()
        p = self.printer
        return (today.isocalendar()[:2], p.page_type, p.household_name, p.include_generated)

    @callback
    def _handle_update(self) -> None:
        if self._cache is not None and self._cache[0] != self._cache_key():
            self._cache = None
            self._attr_image_last_updated = dt_util.utcnow()
        super()._handle_update()

    async def async_image(self) -> bytes | None:
        key = self._cache_key()
        if self._cache is None or self._cache[0] != key:
            self._cache = (key, await self.printer.async_preview())
        return self._cache[1]
