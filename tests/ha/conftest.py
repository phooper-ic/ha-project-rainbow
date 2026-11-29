"""Fixtures for the Home Assistant tests (need pytest-homeassistant-custom-component)."""

from unittest.mock import patch

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from pytest_homeassistant_custom_component.common import MockConfigEntry  # noqa: E402

from custom_components.project_rainbow.const import (  # noqa: E402
    CONF_FORMATS,
    CONF_MEDIA,
    CONF_MODEL,
    CONF_URI,
    DOMAIN,
)
from custom_components.project_rainbow.ipp import decode_response  # noqa: E402
from ipp_fixtures import MODEL, PRINTER_UUID  # noqa: E402

URI = "ipp://printer.test:631/ipp/print"


def reply(raw: bytes):
    """Decode fixture bytes with the integration's own decoder."""
    return decode_response(raw)


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


@pytest.fixture
def mock_send():
    """Patch the async IPP transport (an AsyncMock): set return_value or side_effect."""
    with patch("custom_components.project_rainbow.ipp.async_send") as send:
        yield send


@pytest.fixture
def config_entry() -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        title=MODEL,
        unique_id=PRINTER_UUID,
        data={
            CONF_URI: URI,
            CONF_MODEL: MODEL,
            CONF_FORMATS: ["image/jpeg", "image/pwg-raster"],
            CONF_MEDIA: "iso_a4_210x297mm",
        },
    )
