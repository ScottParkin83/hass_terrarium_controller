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
    """Add the controller enable switch."""
    async_add_entities([TerrariumEnableSwitch(hass.data[DOMAIN][entry.entry_id], entry)])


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
            "model": "Heating and ventilation control",
        }

    @property
    def is_on(self) -> bool:
        return self.coordinator.enabled

    async def async_turn_on(self, **kwargs) -> None:
        await self.coordinator.async_set_enabled(True)

    async def async_turn_off(self, **kwargs) -> None:
        await self.coordinator.async_set_enabled(False)
