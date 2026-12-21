"""Example device-owned schedule."""

from typing import override

from homeassistant.components.device_schedule import (
    DeviceScheduleEntity,
    Program,
    ScheduleCapabilities,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Create the example schedule."""
    async_add_entities(
        [
            DemoSchedule(
                ScheduleCapabilities(
                    step=900,
                    fields={
                        "temperature": {"16": "16 °C", "20": "20 °C", "21": "21 °C"}
                    },
                    max_per_day=6,
                    max_total=24,
                ),
                {
                    "enabled": True,
                    "mode": "Home",
                    "modes": {
                        "Home": [
                            {
                                "days": [1, 2, 3, 4, 5],
                                "slots": [
                                    [21600, 28800, {"temperature": "20"}],
                                    [61200, 79200, {"temperature": "21"}],
                                ],
                            },
                            {
                                "days": [6, 7],
                                "slots": [[28800, 82800, {"temperature": "21"}]],
                            },
                        ],
                        "Away": [
                            {
                                "days": [1, 2, 3, 4, 5, 6, 7],
                                "slots": [[0, 86400, {"temperature": "16"}]],
                            }
                        ],
                    },
                },
            )
        ]
    )


class DemoSchedule(DeviceScheduleEntity):
    """Simulate a device that accepts writes."""

    _attr_name = "Heating schedule"
    _attr_unique_id = "heating_schedule"

    @override
    async def async_write_program(self, program: Program) -> None:
        """Accept changes in memory."""
