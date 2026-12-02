"""Runtime state for one printer: schedule, printing and the last result."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import date, datetime, time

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
    CONF_MESSAGE_SOURCE,
    CONF_MODEL,
    CONF_NAME_ON_POSTER,
    CONF_NOTIFY,
    CONF_QUALITY,
    CONF_URI,
    DAYS,
    DEFAULT_DAY,
    DEFAULT_MESSAGE_SOURCE,
    DEFAULT_NOTIFY,
    DEFAULT_QUALITY,
    DEFAULT_TIME,
    DOMAIN,
    DPI,
    EVENT_PRINT_RESULT,
    FORMAT_AUTO,
    MESSAGE_MIXED,
    PREVIEW_DPI,
    QUALITY_OPTIONS,
    signal_update,
)
from .encoders import choose_format, encode, to_jpeg
from .pages import POSTER, RenderedPage, render_page
from .poster import page_for_media

_LOGGER = logging.getLogger(__name__)

JOB_NAMES = {POSTER: "Monday Motivation"}


@dataclass
class PrintResult:
    """Outcome of one print attempt."""

    success: bool
    when: datetime
    message: str  # the poster's message, or the page's description
    job_id: int | None = None
    error: str | None = None
    dry_run: bool = False
    trigger: str = "manual"
    page: str = POSTER


class RainbowPrinter:
    """Everything Project Rainbow knows and does for one config entry."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.uri: str = entry.data[CONF_URI]
        # The switch, time and select entities restore these at startup.
        self.enabled = True
        self.print_time: time = DEFAULT_TIME
        self.print_day: str = DEFAULT_DAY
        self.page_type: str = POSTER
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
    def quality_name(self) -> str:
        return self.entry.options.get(CONF_QUALITY, DEFAULT_QUALITY)

    @property
    def quality(self) -> int:
        return QUALITY_OPTIONS[self.quality_name]

    @property
    def household_name(self) -> str | None:
        return self.entry.options.get(CONF_NAME_ON_POSTER) or None

    @property
    def include_generated(self) -> bool:
        return self.entry.options.get(CONF_MESSAGE_SOURCE, DEFAULT_MESSAGE_SOURCE) == MESSAGE_MIXED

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

    def _render(self, kind: str, now: datetime, dpi: int, message: str | None,
                fmt: str | None) -> RenderedPage:
        page = page_for_media(self.media)
        details = [
            f"Printer: {self.entry.data.get(CONF_MODEL, self.entry.title)}",
            f"Format: {fmt or 'none'}   Quality: {self.quality_name}   Media: {self.media}",
            f"Printed {now:%Y-%m-%d %H:%M}",
        ]
        return render_page(kind, now.date(), page, dpi, name=self.household_name, message=message,
                           include_generated=self.include_generated, details=details)

    def _render_document(self, kind: str, now: datetime, fmt: str,
                         message: str | None) -> tuple[bytes, RenderedPage]:
        rendered = self._render(kind, now, DPI, message, fmt)
        return encode(rendered.image, fmt, DPI, self.media, self.quality), rendered

    def _render_preview(self, now: datetime) -> bytes:
        rendered = self._render(self.page_type, now, PREVIEW_DPI, None, self.document_format)
        return to_jpeg(rendered.image, PREVIEW_DPI)

    async def async_preview(self) -> bytes:
        """The selected page (this week's poster by default) as a small JPEG."""
        return await self.hass.async_add_executor_job(self._render_preview, dt_util.now())

    async def async_print(self, message: str | None = None, dry_run: bool = False,
                          trigger: str = "manual", page: str | None = None) -> PrintResult:
        """Render and submit exactly one job. Never retries."""
        kind = page or self.page_type
        if self._lock.locked():
            raise HomeAssistantError("A Project Rainbow print is already in progress")
        async with self._lock:
            fmt = self.document_format
            if fmt is None:
                return self._record(self._failure(
                    "The printer accepts none of the supported formats", "", dry_run, trigger, kind))
            try:
                document, rendered = await self.hass.async_add_executor_job(
                    self._render_document, kind, dt_util.now(), fmt, message)
            except Exception as err:  # noqa: BLE001 - report any rendering failure
                self._record(self._failure(f"Could not render the page: {err}", "", dry_run, trigger, kind))
                raise HomeAssistantError(f"Project Rainbow: could not render the page: {err}") from err
            settings = ipp.JobSettings(
                document_format=fmt, media=self.media, print_quality=self.quality,
                job_name=JOB_NAMES.get(kind, rendered.description),
                color_mode="monochrome" if rendered.monochrome else "color",
            )
            body = ipp.job_request(self.uri, settings, document, validate_only=dry_run)
            session = async_get_clientsession(self.hass)
            try:
                resp = await ipp.async_send(session, self.uri, body, has_document=not dry_run)
                job_id = ipp.check_job_response(resp)
            except ipp.IppError as err:
                self._record(self._failure(str(err), rendered.description, dry_run, trigger, kind))
                raise HomeAssistantError(f"Project Rainbow: {err}") from err
            result = PrintResult(True, dt_util.utcnow(), rendered.description, job_id, None, dry_run,
                                 trigger, kind)
            _LOGGER.info("%s accepted by %s (job %s): %s",
                         "Validate-Job" if dry_run else "Print-Job", self.uri, job_id,
                         rendered.description)
            return self._record(result)

    def _failure(self, error: str, text: str, dry_run: bool, trigger: str, page: str) -> PrintResult:
        _LOGGER.error("Project Rainbow %s failed for %s: %s",
                      "test job" if dry_run else "print", self.uri, error)
        return PrintResult(False, dt_util.utcnow(), text, None, error, dry_run, trigger, page)

    @callback
    def _record(self, result: PrintResult) -> PrintResult:
        self.last_result = result
        if result.success and not result.dry_run:
            self.last_success = result
        notification_id = f"{DOMAIN}_{self.entry.entry_id}_failed"
        if result.success:
            persistent_notification.async_dismiss(self.hass, notification_id)
        elif self.entry.options.get(CONF_NOTIFY, DEFAULT_NOTIFY):
            what = ("The test job" if result.dry_run
                    else "This week’s poster" if result.page == POSTER else "The page")
            persistent_notification.async_create(
                self.hass,
                f"{what} was not accepted by {self.entry.title}.\n\n{result.error}\n\n"
                "It will not be retried automatically; press **Print now** to try again.",
                title="Project Rainbow: print failed",
                notification_id=notification_id,
            )
        self.hass.bus.async_fire(EVENT_PRINT_RESULT, {
            "config_entry_id": self.entry.entry_id,
            "success": result.success,
            "dry_run": result.dry_run,
            "trigger": result.trigger,
            "page": result.page,
            "message": result.message,
            "job_id": result.job_id,
            "error": result.error,
        })
        self.async_notify_listeners()
        return result
