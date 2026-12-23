"""Entities backed by a weekly program."""

from abc import abstractmethod
import asyncio
from collections.abc import Callable
from copy import deepcopy
from dataclasses import asdict
from datetime import datetime
from enum import IntFlag
from typing import Any, override
from uuid import uuid4

from homeassistant.components.logbook import async_log_entry
from homeassistant.core import callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity import ToggleEntity
from homeassistant.helpers.event import async_track_point_in_utc_time
from homeassistant.util import dt as dt_util

from .model import Program, ScheduleCapabilities, active_slot


class DeviceScheduleEntityFeature(IntFlag):
    """Controls that the device accepts."""

    ENABLE = 1
    SET_MODE = 2


class DeviceScheduleEntity(ToggleEntity):
    """Provide one device program. Only the provider performs device I/O."""

    _attr_should_poll = False
    _entity_component_unrecorded_attributes = frozenset(
        {"program", "revision", "limits", "next_event"}
    )
    _cancel: Callable[[], None] | None = None

    def __init__(self, capabilities: ScheduleCapabilities, program: Program) -> None:
        """Declare device constraints and the initial readback."""
        self._limits = deepcopy(capabilities)
        self._program = self._limits.grouped_program(program, from_device=True)
        self._revision = uuid4().hex
        self._lock = asyncio.Lock()
        self._attr_is_on = program.get("enabled")
        self._attr_supported_features = 0
        if capabilities.enabled_access == "read_write":
            self._attr_supported_features |= DeviceScheduleEntityFeature.ENABLE
        if capabilities.mode_access == "read_write":
            self._attr_supported_features |= DeviceScheduleEntityFeature.SET_MODE
        self._attr_capability_attributes = {"limits": asdict(self._limits)}

    @abstractmethod
    async def async_write_program(self, program: Program) -> None:
        """Write and confirm a complete program, raising HomeAssistantError on failure."""

    @override
    async def async_added_to_hass(self) -> None:
        """Schedule state updates without issuing device commands."""
        await super().async_added_to_hass()
        self.async_on_remove(self._stop_timer)
        self._refresh()

    @callback
    def _stop_timer(self) -> None:
        if self._cancel:
            self._cancel()
            self._cancel = None

    @callback
    def _refresh(self, _: datetime | None = None) -> None:
        self._stop_timer()
        current, event = active_slot(self._program, dt_util.now())
        self._attr_is_on = self._program.get("enabled")
        self._attr_extra_state_attributes = {
            "program": deepcopy(self._program),
            **({"mode": self._program["mode"]} if "mode" in self._program else {}),
            "revision": self._revision,
            "current_values": current,
            "next_event": event,
        }
        if event:
            self._cancel = async_track_point_in_utc_time(
                self.hass, self._refresh, event
            )
        self.async_write_ha_state()

    def _publish(self, program: Program, *, from_device: bool) -> None:
        if self._program == program:
            return
        key = "modes" if "modes" in program else "groups"
        edited = self._program[key] != program[key]
        self._program = deepcopy(program)
        self._revision = uuid4().hex
        self._refresh()
        if edited:
            state = self.hass.states.get(self.entity_id)
            async_log_entry(
                self.hass,
                state.name if state else self.entity_id,
                "weekly schedule changed on the device"
                if from_device
                else "weekly schedule updated",
                domain="device_schedule",
                entity_id=self.entity_id,
                context=None if from_device else self._context,
            )

    async def async_receive_program(self, program: Program) -> None:
        """Apply an external readback without another write."""
        async with self._lock:
            self._publish(
                self._limits.grouped_program(program, from_device=True),
                from_device=True,
            )

    async def _change(
        self,
        revision: str | None = None,
        program: Program | None = None,
        **changes: Any,
    ) -> None:
        async with self._lock:
            if revision is not None and revision != self._revision:
                raise ServiceValidationError(
                    translation_domain="device_schedule", translation_key="stale"
                )
            candidate = (
                deepcopy(program) if program is not None else self._program | changes
            )
            for field, access in (
                ("enabled", self._limits.enabled_access),
                ("mode", self._limits.mode_access),
            ):
                if access != "read_write" and (
                    field in changes or candidate.get(field) != self._program.get(field)
                ):
                    raise ServiceValidationError(
                        translation_domain="device_schedule",
                        translation_key="not_writable",
                        translation_placeholders={"field": field},
                    )
            try:
                candidate = self._limits.grouped_program(candidate, from_device=False)
                if (
                    "modes" in candidate
                    and candidate["modes"].keys() != self._program["modes"].keys()
                ):
                    raise ServiceValidationError(
                        translation_domain="device_schedule",
                        translation_key="invalid",
                        translation_placeholders={"reason": "Unknown modes"},
                    )
            except ValueError as err:
                raise ServiceValidationError(
                    translation_domain="device_schedule",
                    translation_key="invalid",
                    translation_placeholders={"reason": str(err)},
                ) from err
            if candidate != self._program:
                await self.async_write_program(self._limits.device_program(candidate))
                self._publish(candidate, from_device=False)

    async def async_set_program(self, program: Program, revision: str) -> None:
        """Commit an edited program."""
        await self._change(revision, program=program)

    async def async_set_mode(self, mode: str) -> None:
        """Activate a mode."""
        await self._change(mode=mode)

    @override
    async def async_turn_on(self, **kwargs: Any) -> None:
        """Enable the program."""
        await self._change(enabled=True)

    @override
    async def async_turn_off(self, **kwargs: Any) -> None:
        """Disable the program."""
        await self._change(enabled=False)
