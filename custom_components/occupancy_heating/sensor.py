"""Room control status sensor."""

from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import OccupancyHeatingCoordinator
from .const import CONF_NAME, DOMAIN


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Add a diagnostic status sensor for the configured room."""
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([OccupancyHeatingStatusSensor(coordinator, entry)])


class OccupancyHeatingStatusSensor(
    CoordinatorEntity[OccupancyHeatingCoordinator],
    SensorEntity,
):
    """Expose the current room decision and its inputs."""

    _attr_has_entity_name = True
    _attr_icon = "mdi:home-thermometer"

    def __init__(
        self, coordinator: OccupancyHeatingCoordinator, entry: ConfigEntry
    ) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_control_status"
        self._attr_name = "Heating control status"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry.entry_id)},
            "name": coordinator.settings[CONF_NAME],
            "manufacturer": "Occupancy Heating",
            "model": "Occupancy-aware TRV controller",
        }

    @property
    def native_value(self) -> str | None:
        return (self.coordinator.data or {}).get("status")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            key: value
            for key, value in (self.coordinator.data or {}).items()
            if key != "status"
        }
