"""Native device schedules."""

import logging

import probatio

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import SERVICE_TURN_OFF, SERVICE_TURN_ON
from homeassistant.core import DOMAIN as HOMEASSISTANT_DOMAIN, HomeAssistant
from homeassistant.exceptions import ConfigEntryError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.entity_component import EntityComponent
from homeassistant.helpers.typing import ConfigType
from homeassistant.util.hass_dict import HassKey

from .entity import DeviceScheduleEntity, DeviceScheduleEntityFeature
from .model import Program, ScheduleCapabilities

DOMAIN = "device_schedule"
DATA_COMPONENT: HassKey[EntityComponent[DeviceScheduleEntity]] = HassKey(DOMAIN)
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
__all__ = [
    "DOMAIN",
    "DeviceScheduleEntity",
    "DeviceScheduleEntityFeature",
    "Program",
    "ScheduleCapabilities",
]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up device schedule actions."""
    component = hass.data[DATA_COMPONENT] = EntityComponent[DeviceScheduleEntity](
        logging.getLogger(__name__), DOMAIN, hass
    )
    await component.async_setup(config)
    component.async_register_entity_service(
        SERVICE_TURN_ON,
        {},
        "async_turn_on",
        required_features=[DeviceScheduleEntityFeature.ENABLE],
    )
    component.async_register_entity_service(
        SERVICE_TURN_OFF,
        {},
        "async_turn_off",
        required_features=[DeviceScheduleEntityFeature.ENABLE],
    )
    component.async_register_entity_service(
        "set_mode",
        {probatio.Required("mode"): str},
        "async_set_mode",
        required_features=[DeviceScheduleEntityFeature.SET_MODE],
    )
    component.async_register_entity_service(
        "set_program",
        {probatio.Required("program"): dict, probatio.Required("revision"): str},
        "async_set_program",
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Set up a provider."""
    if not await hass.data[DATA_COMPONENT].async_setup_entry(entry):
        raise ConfigEntryError(
            translation_domain=HOMEASSISTANT_DOMAIN,
            translation_key="platform_setup_failed",
            translation_placeholders={"platform": entry.domain, "domain": DOMAIN},
        )


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Unload a provider."""
    await hass.data[DATA_COMPONENT].async_unload_entry(entry)
