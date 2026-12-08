"""Status sensor for the terrarium controller."""

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import TerrariumCoordinator
from .const import CONF_NAME, DOMAIN


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Add a status entity with the controller's current decision."""
    async_add_entities([TerrariumStatusSensor(hass.data[DOMAIN][entry.entry_id], entry)])


class TerrariumStatusSensor(CoordinatorEntity[TerrariumCoordinator], SensorEntity):
    """Show whether the controller is heating, ventilating, or holding."""

    _attr_has_entity_name = True
    _attr_icon = "mdi:terrarium"

    def __init__(self, coordinator: TerrariumCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_control_status"
        self._attr_name = "Control status"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry.entry_id)},
            "name": coordinator.settings[CONF_NAME],
            "manufacturer": "Terrarium Controller",
            "model": "Heating and ventilation control",
        }

    @property
    def native_value(self) -> str | None:
        return self.coordinator.data.get("status") if self.coordinator.data else None

    @property
    def extra_state_attributes(self) -> dict:
        return {key: value for key, value in (self.coordinator.data or {}).items() if key != "status"}
