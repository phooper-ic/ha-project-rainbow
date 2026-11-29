"""Runtime state for one printer: schedule, printing and the last result."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import date, datetime, time
from typing import Any

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_time_change
from homeassistant.util import dt as dt_util

from . import ipp
from .const import (
    CONF_FORMAT_OVERRIDE,
    CONF_FORMATS,
    CONF_MEDIA,
    CONF_NAME_ON_POSTER,
    CONF_NOTIFY,
    CONF_QUALITY,
    CONF_URI,
    DAYS,
    DEFAULT_DAY,
    DEFAULT_NOTIFY,
    DEFAULT_QUALITY,
    DEFAULT_TIME,
    DOMAIN,
    DPI,
    EVENT_PRINT_RESULT,
    FORMAT_AUTO,
    PREVIEW_DPI,
    QUALITY_OPTIONS,
    signal_update,
)
from .encoders import choose_format, encode, to_jpeg
from .poster import page_for_media, render_poster

_LOGGER = logging.getLogger(__name__)


@dataclass
class PrintResult:
    """Outcome of one print attempt."""

    success: bool
    when: datetime
    message: str
    job_id: int | None = None
    error: str | None = None
    dry_run: bool = False
    trigger: str = "manual"


class RainbowPrinter:
    """Everything Project Rainbow knows and does for one config entry."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.uri: str = entry.data[CONF_URI]
        # Schedule; the switch, time and select entities restore these at startup.
        self.enabled = True
        self.print_time: time = DEFAULT_TIME
        self.print_day: str = DEFAULT_DAY
        self.last_result: PrintResult | None = None
        self.last_success: PrintResult | None = None
        self._lock = asyncio.Lock()
        self._last_scheduled: date | None = None
        self._week: date | None = None
        self._unsub: CALLBACK_TYPE | None = None

    # --- settings ---------------------------------------------------------------

    @property
    def media(self) -> str:
        return self.entry.data.get(CONF_MEDIA) or "iso_a4_210x297mm"

    @property
    def quality(self) -> int:
        return QUALITY_OPTIONS[self.entry.options.get(CONF_QUALITY, DEFAULT_QUALITY)]

    @property
    def household_name(self) -> str | None:
        return self.entry.options.get(CONF_NAME_ON_POSTER) or None

    @property
    def document_format(self) -> str | None:
        override = self.entry.options.get(CONF_FORMAT_OVERRIDE, FORMAT_AUTO)
        return choose_format(self.entry.data.get(CONF_FORMATS, []),
                             None if override == FORMAT_AUTO else override)

    @property
    def problem(self) -> bool:
        return self.last_result is not None and not self.last_result.success

    @callback
    def async_notify_listeners(self) -> None:
        async_dispatcher_send(self.hass, signal_update(self.entry.entry_id))

    # --- schedule ---------------------------------------------------------------

    @callback
    def async_start(self) -> None:
        """Check the schedule at the start of every minute."""
        self._week = self._week_start(dt_util.now().date())
        self._unsub = async_track_time_change(self.hass, self._async_tick, second=0)

    @callback
    def async_stop(self) -> None:
        if self._unsub:
            self._unsub()
            self._unsub = None

    @staticmethod
    def _week_start(day: date) -> date:
        return date.fromordinal(day.toordinal() - day.weekday())

    async def _async_tick(self, now: datetime) -> None:
        now = dt_util.as_local(now)
        week = self._week_start(now.date())
        if week != self._week:  # new week: the preview changes
            self._week = week
            self.async_notify_listeners()
        if not self.enabled or DAYS[now.weekday()] != self.print_day:
            return
        if (now.hour, now.minute) != (self.print_time.hour, self.print_time.minute):
            return
        if self._last_scheduled == now.date():  # at most one scheduled print per day
            return
        self._last_scheduled = now.date()
        try:
            await self.async_print(trigger="schedule")
        except HomeAssistantError:
            pass  # already logged, notified and recorded

    # --- rendering and printing ---------------------------------------------------

    def _render(self, day: date, dpi: int, message: str | None) -> tuple[Any, str]:
        page = page_for_media(self.media)
        return render_poster(day, page=page, dpi=dpi, name=self.household_name, message=message)

    def _render_document(self, day: date, fmt: str, message: str | None) -> tuple[bytes, str]:
        image, text = self._render(day, DPI, message)
        return encode(image, fmt, DPI, self.media, self.quality), text.message

    def _render_preview(self, day: date) -> bytes:
        image, _ = self._render(day, PREVIEW_DPI, None)
        return to_jpeg(image, PREVIEW_DPI)

    async def async_preview(self) -> bytes:
        """This week's poster as a small JPEG for dashboards."""
        return await self.hass.async_add_executor_job(self._render_preview, dt_util.now().date())

    async def async_print(self, message: str | None = None, dry_run: bool = False,
                          trigger: str = "manual") -> PrintResult:
        """Render and submit exactly one job. Never retries."""
        if self._lock.locked():
            raise HomeAssistantError("A Project Rainbow print is already in progress")
        async with self._lock:
            fmt = self.document_format
            if fmt is None:
                return self._record(self._failure(
                    "The printer accepts none of the supported formats", "", dry_run, trigger))
            day = dt_util.now().date()
            try:
                document, text = await self.hass.async_add_executor_job(
                    self._render_document, day, fmt, message)
            except Exception as err:  # noqa: BLE001 - report any rendering failure
                self._record(self._failure(f"Could not render the poster: {err}", "", dry_run, trigger))
                raise HomeAssistantError(f"Project Rainbow: could not render the poster: {err}") from err
            settings = ipp.JobSettings(document_format=fmt, media=self.media,
                                       print_quality=self.quality)
            body = ipp.job_request(self.uri, settings, document, validate_only=dry_run)
            session = async_get_clientsession(self.hass)
            try:
                resp = await ipp.async_send(session, self.uri, body, has_document=not dry_run)
                job_id = ipp.check_job_response(resp)
            except ipp.IppError as err:
                self._record(self._failure(str(err), text, dry_run, trigger))
                raise HomeAssistantError(f"Project Rainbow: {err}") from err
            result = PrintResult(True, dt_util.utcnow(), text, job_id, None, dry_run, trigger)
            _LOGGER.info("%s accepted by %s (job %s): %s",
                         "Validate-Job" if dry_run else "Print-Job", self.uri, job_id, text)
            return self._record(result)

    def _failure(self, error: str, text: str, dry_run: bool, trigger: str) -> PrintResult:
        _LOGGER.error("Project Rainbow %s failed for %s: %s",
                      "test job" if dry_run else "print", self.uri, error)
        return PrintResult(False, dt_util.utcnow(), text, None, error, dry_run, trigger)

    @callback
    def _record(self, result: PrintResult) -> PrintResult:
        self.last_result = result
        if result.success and not result.dry_run:
            self.last_success = result
        notification_id = f"{DOMAIN}_{self.entry.entry_id}_failed"
        if result.success:
            persistent_notification.async_dismiss(self.hass, notification_id)
        elif self.entry.options.get(CONF_NOTIFY, DEFAULT_NOTIFY):
            persistent_notification.async_create(
                self.hass,
                f"{'The test job' if result.dry_run else 'This week’s poster'} was not "
                f"accepted by {self.entry.title}.\n\n{result.error}\n\nIt will not be retried "
                "automatically; press **Print now** to try again.",
                title="Project Rainbow: print failed",
                notification_id=notification_id,
            )
        self.hass.bus.async_fire(EVENT_PRINT_RESULT, {
            "config_entry_id": self.entry.entry_id,
            "success": result.success,
            "dry_run": result.dry_run,
            "trigger": result.trigger,
            "message": result.message,
            "job_id": result.job_id,
            "error": result.error,
        })
        self.async_notify_listeners()
        return result
