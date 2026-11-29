"""Constants for Project Rainbow."""

from __future__ import annotations

from datetime import time

DOMAIN = "project_rainbow"

CONF_URI = "uri"
CONF_FORMATS = "formats"
CONF_MEDIA = "media"
CONF_MODEL = "model"

CONF_QUALITY = "quality"
CONF_NOTIFY = "notify_on_failure"
CONF_NAME_ON_POSTER = "household_name"
CONF_FORMAT_OVERRIDE = "document_format"

QUALITY_OPTIONS = {"draft": 3, "normal": 4, "high": 5}
DEFAULT_QUALITY = "normal"
DEFAULT_NOTIFY = True
DEFAULT_TIME = time(8, 0)
DEFAULT_DAY = "monday"
DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]

FORMAT_AUTO = "auto"
DPI = 300
PREVIEW_DPI = 96

EVENT_PRINT_RESULT = f"{DOMAIN}_print_result"
SERVICE_PRINT = "print"
ATTR_CONFIG_ENTRY_ID = "config_entry_id"
ATTR_MESSAGE = "message"
ATTR_DRY_RUN = "dry_run"


def signal_update(entry_id: str) -> str:
    """Dispatcher signal sent when a printer's state changes."""
    return f"{DOMAIN}_update_{entry_id}"
