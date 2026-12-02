"""Config and options flow tests."""

from ipaddress import ip_address

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

from custom_components.project_rainbow import ipp
from custom_components.project_rainbow.const import (
    CONF_FORMAT_OVERRIDE,
    CONF_MESSAGE_SOURCE,
    CONF_NAME_ON_POSTER,
    CONF_NOTIFY,
    CONF_QUALITY,
    CONF_URI,
    DOMAIN,
)
from ipp_fixtures import MODEL, PRINTER_UUID, printer_response

from .conftest import reply


async def test_user_flow_creates_entry(hass: HomeAssistant, mock_send) -> None:
    mock_send.return_value = reply(printer_response())
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.FORM

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_URI: "printer.test"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == MODEL
    assert result["data"][CONF_URI] == "ipp://printer.test/ipp/print"
    assert result["data"]["formats"] == ["image/jpeg", "image/urf", "image/pwg-raster"]
    assert result["result"].unique_id == PRINTER_UUID


async def test_user_flow_cannot_connect(hass: HomeAssistant, mock_send) -> None:
    mock_send.side_effect = ipp.IppError("boom")
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_URI: "printer.test"})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}


async def test_user_flow_invalid_uri(hass: HomeAssistant, mock_send) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_URI: "ftp://printer.test"})
    assert result["errors"] == {CONF_URI: "invalid_uri"}
    mock_send.assert_not_called()


async def test_unsupported_printer_aborts(hass: HomeAssistant, mock_send) -> None:
    mock_send.return_value = reply(printer_response(formats=["image/urf"]))
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_URI: "printer.test"})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "unsupported_printer"


def _discovery(uuid: str = PRINTER_UUID) -> ZeroconfServiceInfo:
    return ZeroconfServiceInfo(
        ip_address=ip_address("192.0.2.10"),
        ip_addresses=[ip_address("192.0.2.10")],
        hostname="printer.local.",
        name=f"{MODEL}._ipp._tcp.local.",
        port=631,
        type="_ipp._tcp.local.",
        properties={"rp": "ipp/print", "ty": MODEL, "UUID": uuid.upper()},
    )


async def test_zeroconf_flow(hass: HomeAssistant, mock_send) -> None:
    mock_send.return_value = reply(printer_response())
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_ZEROCONF}, data=_discovery())
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "zeroconf_confirm"

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_URI] == "ipp://192.0.2.10:631/ipp/print"
    assert result["result"].unique_id == PRINTER_UUID


async def test_zeroconf_already_configured(hass: HomeAssistant, mock_send, config_entry) -> None:
    config_entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_ZEROCONF}, data=_discovery())
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    mock_send.assert_not_called()


async def test_options_flow(hass: HomeAssistant, config_entry) -> None:
    config_entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(config_entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(result["flow_id"], {
        CONF_QUALITY: "high",
        CONF_MESSAGE_SOURCE: "mixed",
        CONF_NOTIFY: False,
        CONF_NAME_ON_POSTER: "Testers",
        CONF_FORMAT_OVERRIDE: "image/pwg-raster",
    })
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert config_entry.options[CONF_QUALITY] == "high"
    assert config_entry.options[CONF_NAME_ON_POSTER] == "Testers"
    assert config_entry.options[CONF_MESSAGE_SOURCE] == "mixed"
