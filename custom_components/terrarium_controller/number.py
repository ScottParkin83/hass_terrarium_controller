"""Editable temperature and humidity setpoints."""

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import TerrariumCoordinator
from .const import (
    CONF_HUMIDITY_HYSTERESIS,
    CONF_MAX_HUMIDITY,
    CONF_MAX_TEMPERATURE,
    CONF_MIN_FAN_TEMPERATURE,
    CONF_MIN_HUMIDITY,
    CONF_NAME,
    CONF_TARGET_HUMIDITY,
    CONF_TARGET_TEMPERATURE,
    CONF_TEMPERATURE_HYSTERESIS,
    DOMAIN,
)


SETTINGS = (
    (CONF_TARGET_TEMPERATURE, "Target temperature", 0, 60, 0.5, UnitOfTemperature.CELSIUS),
    (CONF_MAX_TEMPERATURE, "Maximum safe temperature", 1, 70, 0.5, UnitOfTemperature.CELSIUS),
    (CONF_MIN_FAN_TEMPERATURE, "Minimum fan temperature", 0, 50, 0.5, UnitOfTemperature.CELSIUS),
    (CONF_TEMPERATURE_HYSTERESIS, "Temperature deadband", 0.2, 10, 0.1, UnitOfTemperature.CELSIUS),
    (CONF_MIN_HUMIDITY, "Minimum humidity", 0, 99, 1, "%"),
    (CONF_TARGET_HUMIDITY, "Target humidity", 1, 100, 1, "%"),
    (CONF_MAX_HUMIDITY, "Maximum humidity", 1, 100, 1, "%"),
    (CONF_HUMIDITY_HYSTERESIS, "Humidity deadband", 1, 30, 1, "%"),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Add number entities for all control thresholds and deadbands."""
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            TerrariumSettingNumber(coordinator, entry, *setting)
            for setting in SETTINGS
        ]
    )


class TerrariumSettingNumber(
    CoordinatorEntity[TerrariumCoordinator], NumberEntity
):
    """Expose one controller setting as an editable Home Assistant number."""

    _attr_has_entity_name = True
    _attr_mode = NumberMode.BOX

    def __init__(
        self,
        coordinator: TerrariumCoordinator,
        entry: ConfigEntry,
        key: str,
        name: str,
        minimum: float,
        maximum: float,
        step: float,
        unit: str,
    ) -> None:
        super().__init__(coordinator)
        self._key = key
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_name = name
        self._attr_native_min_value = minimum
        self._attr_native_max_value = maximum
        self._attr_native_step = step
        self._attr_native_unit_of_measurement = unit
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry.entry_id)},
            "name": coordinator.settings[CONF_NAME],
            "manufacturer": "Terrarium Controller",
            "model": "Heating and humidity control",
        }

    @property
    def native_value(self) -> float:
        return float(self.coordinator.settings[self._key])

    async def async_set_native_value(self, value: float) -> None:
        await self.coordinator.async_set_setting(self._key, value)
