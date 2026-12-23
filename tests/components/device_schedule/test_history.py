"""Regression tests for program edits and recorded attribute transitions."""

from datetime import timedelta
from typing import override

from freezegun.api import FrozenDateTimeFactory
from pytest_homeassistant.common import async_capture_events, async_fire_time_changed
from pytest_homeassistant.components.recorder.common import async_wait_recording_done

from homeassistant.components.device_schedule import (
    DATA_COMPONENT,
    DOMAIN,
    DeviceScheduleEntity,
    Program,
    ScheduleCapabilities,
)
from homeassistant.components.recorder import Recorder
from homeassistant.components.recorder.history import get_significant_states
from homeassistant.const import EVENT_LOGBOOK_ENTRY
from homeassistant.core import Context, HomeAssistant, State
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

from .test_model import FIELDS, program


class Schedule(DeviceScheduleEntity):
    """Simulate a device accepting program changes."""

    _attr_name = "Test"

    @override
    async def async_write_program(self, program: Program) -> None:
        """Confirm the write."""


async def test_program_activity(hass: HomeAssistant) -> None:
    """Only confirmed weekly edits emit an activity event."""
    events = async_capture_events(hass, EVENT_LOGBOOK_ENTRY)
    assert await async_setup_component(hass, DOMAIN, {})
    original = program()
    original["modes"]["B"] = original["modes"]["A"]
    entity = Schedule(
        ScheduleCapabilities(
            step=60,
            fields=FIELDS,
            enabled_access="read_write",
            mode_access="read_write",
        ),
        original,
    )
    await hass.data[DATA_COMPONENT].async_add_entities([entity])
    await entity.async_turn_off()
    await entity.async_turn_on()
    await entity.async_set_mode("B")
    await hass.async_block_till_done()
    assert not events

    edited = program()
    edited["modes"]["B"] = original["modes"]["B"]
    edited["mode"] = "B"
    edited["modes"]["A"][0]["slots"][0][2]["level"] = "2"
    context = Context()
    current = hass.states.get(entity.entity_id)
    assert current is not None
    await hass.services.async_call(
        DOMAIN,
        "set_program",
        {
            "entity_id": entity.entity_id,
            "program": edited,
            "revision": current.attributes["revision"],
        },
        blocking=True,
        context=context,
    )
    await entity.async_receive_program(edited)
    await hass.async_block_till_done()
    assert len(events) == 1
    assert events[0].context.id == context.id
    assert events[0].data["entity_id"] == entity.entity_id
    assert "program" not in events[0].data
    await entity.async_receive_program(original)
    await hass.async_block_till_done()
    assert len(events) == 2
    assert events[1].data["message"] != events[0].data["message"]
    await entity.async_remove()


async def test_attribute_history(
    recorder_mock: Recorder, hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """A timer changes only the recorded order, without logging a program edit."""
    freezer.move_to(dt_util.now().replace(hour=0, minute=0, second=5, microsecond=0))
    start = dt_util.utcnow() - timedelta(seconds=1)
    events = async_capture_events(hass, EVENT_LOGBOOK_ENTRY)
    assert await async_setup_component(hass, DOMAIN, {})
    entity = Schedule(
        ScheduleCapabilities(
            step=60, fields=FIELDS, enabled_access="read", mode_access="read"
        ),
        program(),
    )
    await hass.data[DATA_COMPONENT].async_add_entities([entity])
    for _ in range(2):
        freezer.tick(timedelta(minutes=1))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
    await async_wait_recording_done(hass)
    history = get_significant_states(
        hass, start, entity_ids=[entity.entity_id], minimal_response=True
    )
    records = history[entity.entity_id]
    for state, expected in zip(
        records, [{"level": "1"}, None, {"level": "2"}], strict=True
    ):
        assert isinstance(state, State)
        assert state.attributes["current_values"] == expected
        assert state.state == "on"
        assert state.attributes["mode"] == "A"
        assert not {"program", "revision", "limits", "next_event"}.intersection(
            state.attributes
        )
    assert not events
    await entity.async_remove()
