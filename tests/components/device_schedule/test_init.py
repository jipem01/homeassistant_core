"""Test the device schedule action contract."""

from unittest.mock import AsyncMock

import pytest

from homeassistant.components.device_schedule import (
    DATA_COMPONENT,
    DOMAIN,
    DeviceScheduleEntity,
    ScheduleCapabilities,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.setup import async_setup_component

from .test_model import FIELDS, program


async def test_actions(hass: HomeAssistant) -> None:
    """A stale draft or rejected write must not replace the current program."""

    class Provider(DeviceScheduleEntity):
        _attr_name = "Test"
        async_write_program = AsyncMock()

    assert await async_setup_component(hass, DOMAIN, {})
    entity = Provider(
        ScheduleCapabilities(
            enabled_access="read_write",
            mode_access="read_write",
            step=60,
            fields=FIELDS,
        ),
        program(),
    )
    await hass.data[DATA_COMPONENT].async_add_entities([entity])
    target = {"entity_id": entity.entity_id}
    old = hass.states.get(entity.entity_id)
    await hass.services.async_call(DOMAIN, "turn_off", target, blocking=True)
    assert hass.states.get(entity.entity_id).state == "off"
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            "set_program",
            {**target, "revision": old.attributes["revision"], "program": program()},
            blocking=True,
        )
    entity.async_write_program.assert_awaited_once()
    entity.async_write_program.side_effect = HomeAssistantError("Rejected")
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(DOMAIN, "turn_on", target, blocking=True)
    assert hass.states.get(entity.entity_id).state == "off"
    await entity.async_remove()


@pytest.mark.parametrize("enabled_access", ["none", "read", "read_write"])
@pytest.mark.parametrize("mode_access", ["none", "read", "read_write"])
async def test_controls(
    hass: HomeAssistant, enabled_access: str, mode_access: str
) -> None:
    """Check independent controls and prevent writes through a complete replacement."""

    class Provider(DeviceScheduleEntity):
        _attr_name = "Access"
        async_write_program = AsyncMock()

    assert await async_setup_component(hass, DOMAIN, {})
    limits = ScheduleCapabilities(
        step=60, fields=FIELDS, enabled_access=enabled_access, mode_access=mode_access
    )
    data = program()
    data["modes"]["B"] = data["modes"]["A"]
    if enabled_access == "none":
        del data["enabled"]
    if mode_access == "none":
        data["groups"] = data.pop("modes")["A"]
        del data["mode"]
    entity = Provider(limits, data)
    await hass.data[DATA_COMPONENT].async_add_entities([entity])
    state = hass.states.get(entity.entity_id)
    assert state.state == ("unknown" if enabled_access == "none" else "on")
    assert ("mode" in state.attributes) == (mode_access != "none")
    assert state.attributes["program"] == data
    for field, access, value in (
        ("enabled", enabled_access, False),
        ("mode", mode_access, "B"),
    ):
        if access == "read_write":
            continue
        with pytest.raises(ServiceValidationError):
            await entity.async_set_program(
                data | {field: value}, state.attributes["revision"]
            )
        change = (
            entity.async_turn_off()
            if field == "enabled"
            else entity.async_set_mode("B")
        )
        with pytest.raises(ServiceValidationError):
            await change
    entity.async_write_program.assert_not_awaited()
    groups = data["groups"] if mode_access == "none" else data["modes"]["A"]
    groups[0]["slots"][0][2]["level"] = "2"
    await entity.async_set_program(data, state.attributes["revision"])
    entity.async_write_program.assert_awaited_once_with(data)
    if enabled_access == "read_write":
        await entity.async_turn_off()
        assert hass.states.get(entity.entity_id).state == "off"
    if mode_access == "read_write":
        await entity.async_set_mode("B")
        assert hass.states.get(entity.entity_id).attributes["mode"] == "B"
    await entity.async_remove()
