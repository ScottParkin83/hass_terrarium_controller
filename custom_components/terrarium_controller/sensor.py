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
    """Add status and per-output decision entities."""
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            TerrariumStatusSensor(coordinator, entry),
            TerrariumDecisionSensor(
                coordinator,
                entry,
                "Heating decision",
                "heater_requested",
                "heater_reason",
                "heater_state_reported",
                "heater_entity",
            ),
            TerrariumDecisionSensor(
                coordinator,
                entry,
                "Ventilation decision",
                "fan_requested",
                "fan_reason",
                "fan_state_reported",
                "fan_entity",
            ),
            TerrariumDecisionSensor(
                coordinator,
                entry,
                "Mister decision",
                "mister_requested",
                "mister_reason",
                "mister_state_reported",
                "mister_entity",
            ),
        ]
    )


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
            "model": "Temperature and humidity control",
        }

    @property
    def native_value(self) -> str | None:
        return self.coordinator.data.get("status") if self.coordinator.data else None

    @property
    def extra_state_attributes(self) -> dict:
        return {key: value for key, value in (self.coordinator.data or {}).items() if key != "status"}


class TerrariumDecisionSensor(CoordinatorEntity[TerrariumCoordinator], SensorEntity):
    """Show an output's requested state and the reason for the decision."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: TerrariumCoordinator,
        entry: ConfigEntry,
        name: str,
        decision_key: str,
        reason_key: str,
        reported_state_key: str,
        output_entity_key: str,
    ) -> None:
        super().__init__(coordinator)
        self._decision_key = decision_key
        self._reason_key = reason_key
        self._reported_state_key = reported_state_key
        self._output_entity_key = output_entity_key
        self._attr_unique_id = f"{entry.entry_id}_{decision_key}"
        self._attr_name = name
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry.entry_id)},
            "name": coordinator.settings[CONF_NAME],
            "manufacturer": "Terrarium Controller",
            "model": "Temperature and humidity control",
        }

    @property
    def native_value(self) -> str | None:
        requested = (self.coordinator.data or {}).get(self._decision_key)
        if not isinstance(requested, bool):
            return None
        return "on" if requested else "off"

    @property
    def extra_state_attributes(self) -> dict:
        data = self.coordinator.data or {}
        return {
            "reason": data.get(self._reason_key),
            "output_entity": data.get(self._output_entity_key),
            "reported_device_state": data.get(self._reported_state_key),
        }
