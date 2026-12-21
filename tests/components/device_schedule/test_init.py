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
    entity = Provider(ScheduleCapabilities(step=60, fields=FIELDS), program())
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
