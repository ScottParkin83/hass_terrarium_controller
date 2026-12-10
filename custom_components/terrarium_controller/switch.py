"""Pause/resume switch for the terrarium controller."""

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import TerrariumCoordinator
from .const import CONF_NAME, DOMAIN


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Add switches for automatic control and scheduled night mode."""
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            TerrariumEnableSwitch(coordinator, entry),
            TerrariumNightModeSwitch(coordinator, entry),
        ]
    )


class TerrariumEnableSwitch(CoordinatorEntity[TerrariumCoordinator], SwitchEntity):
    """Enable or pause automatic equipment control."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: TerrariumCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_automatic_control"
        self._attr_name = "Automatic control"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry.entry_id)},
            "name": coordinator.settings[CONF_NAME],
            "manufacturer": "Terrarium Controller",
            "model": "Temperature and humidity control",
        }

    @property
    def is_on(self) -> bool:
        return self.coordinator.enabled

    async def async_turn_on(self, **kwargs) -> None:
        await self.coordinator.async_set_enabled(True)

    async def async_turn_off(self, **kwargs) -> None:
        await self.coordinator.async_set_enabled(False)


class TerrariumNightModeSwitch(CoordinatorEntity[TerrariumCoordinator], SwitchEntity):
    """Enable or disable the scheduled night ventilation behavior."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: TerrariumCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_night_mode"
        self._attr_name = "Night mode"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry.entry_id)},
            "name": coordinator.settings[CONF_NAME],
            "manufacturer": "Terrarium Controller",
            "model": "Temperature and humidity control",
        }

    @property
    def is_on(self) -> bool:
        return self.coordinator.night_mode_enabled

    async def async_turn_on(self, **kwargs) -> None:
        await self.coordinator.async_set_night_mode_enabled(True)

    async def async_turn_off(self, **kwargs) -> None:
        await self.coordinator.async_set_night_mode_enabled(False)
