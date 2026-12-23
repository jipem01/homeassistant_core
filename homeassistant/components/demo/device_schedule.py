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
                "heating_schedule",
                "Planning fil pilote",
                ScheduleCapabilities(
                    step=900,
                    enabled_access="read_write",
                    mode_access="read_write",
                    fields={
                        "Ordre": {
                            "comfort": "Confort",
                            "comfort_minus_1": "Confort −1 °C",
                            "comfort_minus_2": "Confort −2 °C",
                            "eco": "Éco",
                            "frost_protection": "Hors gel",
                            "off": "Arrêt",
                        }
                    },
                    max_per_day=6,
                    max_total=42,
                ),
                {
                    "enabled": True,
                    "mode": "Home",
                    "modes": {
                        "Home": [
                            {
                                "days": [1, 2, 3, 4, 5],
                                "slots": [
                                    [0, 21600, {"Ordre": "eco"}],
                                    [21600, 28800, {"Ordre": "comfort"}],
                                    [28800, 61200, {"Ordre": "eco"}],
                                    [61200, 79200, {"Ordre": "comfort"}],
                                    [79200, 86400, {"Ordre": "comfort_minus_2"}],
                                ],
                            },
                            {
                                "days": [6, 7],
                                "slots": [
                                    [0, 28800, {"Ordre": "eco"}],
                                    [28800, 43200, {"Ordre": "comfort"}],
                                    [43200, 61200, {"Ordre": "comfort_minus_1"}],
                                    [61200, 82800, {"Ordre": "comfort"}],
                                    [82800, 86400, {"Ordre": "eco"}],
                                ],
                            },
                        ],
                        "Away": [
                            {
                                "days": [1, 2, 3, 4, 5, 6, 7],
                                "slots": [[0, 86400, {"Ordre": "frost_protection"}]],
                            }
                        ],
                    },
                },
            ),
            DemoSchedule(
                "schedule_read_controls",
                "Planning avec commandes en lecture seule",
                ScheduleCapabilities(
                    step=900,
                    fields={"Ordre": {"eco": "Éco", "comfort": "Confort"}},
                    enabled_access="read",
                    mode_access="read",
                ),
                {
                    "enabled": True,
                    "mode": "Home",
                    "modes": {
                        mode: [
                            {
                                "days": list(range(1, 8)),
                                "slots": [[0, 86400, {"Ordre": order}]],
                            }
                        ]
                        for mode, order in (("Home", "comfort"), ("Away", "eco"))
                    },
                },
            ),
            DemoSchedule(
                "schedule_week_only",
                "Planning sans commandes",
                ScheduleCapabilities(
                    step=1,
                    day_policy="daily",
                    fields={"Ordre": {"eco": "Éco", "comfort": "Confort"}},
                ),
                {
                    "groups": [
                        {
                            "days": [day],
                            "slots": [
                                [28800, 28801, {"Ordre": "comfort"}],
                                [28801, 28802, {"Ordre": "eco"}],
                            ],
                        }
                        for day in range(1, 8)
                    ]
                },
            ),
        ]
    )


class DemoSchedule(DeviceScheduleEntity):
    """Simulate a device that accepts writes."""

    def __init__(
        self,
        unique_id: str,
        name: str,
        capabilities: ScheduleCapabilities,
        program: Program,
    ) -> None:
        """Simulate devices with different control capabilities."""
        super().__init__(capabilities, program)
        self._attr_name = name
        self._attr_unique_id = unique_id

    @override
    async def async_write_program(self, program: Program) -> None:
        """Accept changes in memory."""
