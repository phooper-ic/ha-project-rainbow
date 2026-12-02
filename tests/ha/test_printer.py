"""Setup, printing, failure handling and the schedule."""

from datetime import datetime
from unittest.mock import patch

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant, State
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    async_capture_events,
    async_fire_time_changed,
    mock_restore_cache,
)

from custom_components.project_rainbow import ipp
from custom_components.project_rainbow.const import DOMAIN, EVENT_PRINT_RESULT
from ipp_fixtures import PRINTER_UUID, job_accepted, response_bytes

from .conftest import reply


def _entity_id(hass: HomeAssistant, platform: str, key: str) -> str:
    entity_id = er.async_get(hass).async_get_entity_id(platform, DOMAIN, f"{PRINTER_UUID}_{key}")
    assert entity_id, key
    return entity_id


async def _setup(hass: HomeAssistant, entry) -> None:
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_entities_created(hass: HomeAssistant, config_entry) -> None:
    await _setup(hass, config_entry)
    for platform, key, state in [
        ("switch", "weekly_print", "on"),
        ("time", "print_time", "08:00:00"),
        ("select", "print_day", "monday"),
        ("select", "page_type", "poster"),
        ("binary_sensor", "problem", "off"),
        ("sensor", "last_print", "unknown"),
    ]:
        assert hass.states.get(_entity_id(hass, platform, key)).state == state
    _entity_id(hass, "button", "print_now")
    for kind in ("purge_all", "purge_cyan", "purge_magenta", "purge_yellow", "purge_black"):
        _entity_id(hass, "button", kind)
    _entity_id(hass, "image", "poster_preview")


async def test_print_now_success(hass: HomeAssistant, config_entry, mock_send) -> None:
    await _setup(hass, config_entry)
    events = async_capture_events(hass, EVENT_PRINT_RESULT)
    mock_send.return_value = reply(job_accepted(7))

    await hass.services.async_call("button", "press",
                                   {"entity_id": _entity_id(hass, "button", "print_now")},
                                   blocking=True)

    assert mock_send.call_count == 1
    body = mock_send.call_args.args[2]
    assert body[3] == ipp.PRINT_JOB and len(body) > 10_000  # carries the poster
    assert mock_send.call_args.kwargs["has_document"] is True
    state = hass.states.get(_entity_id(hass, "sensor", "last_print"))
    assert state.state != "unknown" and state.attributes["job_id"] == 7
    assert events[-1].data["success"] is True


async def test_print_failure_notifies_and_does_not_retry(hass: HomeAssistant, config_entry,
                                                         mock_send) -> None:
    await _setup(hass, config_entry)
    mock_send.side_effect = ipp.IppError("Could not reach the printer: refused")

    with patch("custom_components.project_rainbow.printer.persistent_notification") as pn:
        with pytest.raises(HomeAssistantError):
            await hass.services.async_call("button", "press",
                                           {"entity_id": _entity_id(hass, "button", "print_now")},
                                           blocking=True)
        await hass.async_block_till_done(wait_background_tasks=True)

    assert mock_send.call_count == 1
    problem = hass.states.get(_entity_id(hass, "binary_sensor", "problem"))
    assert problem.state == "on" and "refused" in problem.attributes["error"]
    pn.async_create.assert_called_once()
    assert "refused" in pn.async_create.call_args.args[1]


async def test_refused_job_is_a_failure(hass: HomeAssistant, config_entry, mock_send) -> None:
    await _setup(hass, config_entry)
    mock_send.return_value = reply(response_bytes(0x040A, message="unsupported format"))
    with pytest.raises(HomeAssistantError, match="unsupported format"):
        await hass.services.async_call(DOMAIN, "print", {}, blocking=True, return_response=True)


async def test_print_action_dry_run(hass: HomeAssistant, config_entry, mock_send) -> None:
    await _setup(hass, config_entry)
    mock_send.return_value = reply(response_bytes(0x0000))
    response = await hass.services.async_call(
        DOMAIN, "print", {"dry_run": True, "message": "Testing!"}, blocking=True,
        return_response=True)
    assert response == {"job_id": None, "message": "Testing!", "page": "poster", "dry_run": True}
    body = mock_send.call_args.args[2]
    assert body[3] == ipp.VALIDATE_JOB
    assert mock_send.call_args.kwargs["has_document"] is False
    # A dry run is not a print.
    assert hass.states.get(_entity_id(hass, "sensor", "last_print")).state == "unknown"


async def test_schedule_prints_once(hass: HomeAssistant, config_entry, mock_send,
                                    freezer: FrozenDateTimeFactory) -> None:
    monday = datetime(2026, 11, 30, 7, 59, 30, tzinfo=dt_util.get_default_time_zone())
    freezer.move_to(monday)
    await _setup(hass, config_entry)
    mock_send.return_value = reply(job_accepted())

    for second in (0, 0, 30):  # the 08:00 tick (twice) and a later one
        freezer.move_to(monday.replace(hour=8, minute=0, second=second))
        async_fire_time_changed(hass, monday.replace(hour=8, minute=0, second=second))
        await hass.async_block_till_done(wait_background_tasks=True)
    assert mock_send.call_count == 1


async def test_schedule_respects_switch_and_day(hass: HomeAssistant, config_entry, mock_send,
                                                freezer: FrozenDateTimeFactory) -> None:
    tuesday = datetime(2026, 12, 1, 7, 59, 30, tzinfo=dt_util.get_default_time_zone())
    freezer.move_to(tuesday)
    await _setup(hass, config_entry)
    mock_send.return_value = reply(job_accepted())

    at_eight = tuesday.replace(hour=8, minute=0, second=0)
    freezer.move_to(at_eight)
    async_fire_time_changed(hass, at_eight)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert mock_send.call_count == 0  # Tuesday

    await hass.services.async_call("select", "select_option", {
        "entity_id": _entity_id(hass, "select", "print_day"), "option": "tuesday"}, blocking=True)
    await hass.services.async_call("switch", "turn_off", {
        "entity_id": _entity_id(hass, "switch", "weekly_print")}, blocking=True)
    at_nine = tuesday.replace(hour=9, minute=0, second=0)
    await hass.services.async_call("time", "set_value", {
        "entity_id": _entity_id(hass, "time", "print_time"), "time": "09:00:00"}, blocking=True)
    freezer.move_to(at_nine)
    async_fire_time_changed(hass, at_nine)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert mock_send.call_count == 0  # switched off


async def test_unload(hass: HomeAssistant, config_entry) -> None:
    await _setup(hass, config_entry)
    assert await hass.config_entries.async_unload(config_entry.entry_id)


async def test_purge_black_prints_in_monochrome(hass: HomeAssistant, config_entry, mock_send) -> None:
    await _setup(hass, config_entry)
    mock_send.return_value = reply(job_accepted(9))
    response = await hass.services.async_call(DOMAIN, "print", {"page": "purge_black"},
                                              blocking=True, return_response=True)
    assert response["page"] == "purge_black" and response["message"] == "Purge page: black"
    body = mock_send.call_args.args[2]
    assert b"monochrome" in body and b"Purge page: black" in body


async def test_page_type_select_drives_print_now(hass: HomeAssistant, config_entry, mock_send) -> None:
    await _setup(hass, config_entry)
    mock_send.return_value = reply(job_accepted(3))
    await hass.services.async_call("select", "select_option", {
        "entity_id": _entity_id(hass, "select", "page_type"), "option": "test_page"}, blocking=True)
    await hass.services.async_call("button", "press",
                                   {"entity_id": _entity_id(hass, "button", "print_now")},
                                   blocking=True)
    body = mock_send.call_args.args[2]
    assert b"Test page" in body and b"monochrome" not in body
    state = hass.states.get(_entity_id(hass, "sensor", "last_print"))
    assert state.attributes["page"] == "test_page"


async def test_page_type_offers_only_weekly_pages(hass: HomeAssistant, config_entry) -> None:
    await _setup(hass, config_entry)
    state = hass.states.get(_entity_id(hass, "select", "page_type"))
    assert state.attributes["options"] == ["poster", "test_page"]


async def test_restored_purge_page_type_falls_back_to_poster(hass: HomeAssistant, config_entry) -> None:
    registry = er.async_get(hass)
    config_entry.add_to_hass(hass)
    entity_id = registry.async_get_or_create(
        "select", DOMAIN, f"{PRINTER_UUID}_page_type", config_entry=config_entry).entity_id
    mock_restore_cache(hass, [State(entity_id, "purge_cyan")])
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == "poster"


async def test_purge_button_prints_one_monochrome_page(hass: HomeAssistant, config_entry,
                                                       mock_send) -> None:
    await _setup(hass, config_entry)
    mock_send.return_value = reply(job_accepted(11))
    await hass.services.async_call("button", "press",
                                   {"entity_id": _entity_id(hass, "button", "purge_black")},
                                   blocking=True)
    assert mock_send.call_count == 1
    body = mock_send.call_args.args[2]
    assert b"monochrome" in body and b"Purge page: black" in body
    # A manual purge doesn't change what the schedule prints.
    assert hass.states.get(_entity_id(hass, "select", "page_type")).state == "poster"


async def test_schedule_prints_selected_test_page(hass: HomeAssistant, config_entry, mock_send,
                                                  freezer: FrozenDateTimeFactory) -> None:
    monday = datetime(2026, 11, 30, 7, 59, 30, tzinfo=dt_util.get_default_time_zone())
    freezer.move_to(monday)
    await _setup(hass, config_entry)
    await hass.services.async_call("select", "select_option", {
        "entity_id": _entity_id(hass, "select", "page_type"), "option": "test_page"}, blocking=True)
    mock_send.return_value = reply(job_accepted())
    at_eight = monday.replace(hour=8, minute=0, second=0)
    freezer.move_to(at_eight)
    async_fire_time_changed(hass, at_eight)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert mock_send.call_count == 1
    assert b"Test page" in mock_send.call_args.args[2]
