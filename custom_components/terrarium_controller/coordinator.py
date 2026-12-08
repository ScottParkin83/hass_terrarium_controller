"""Periodic thermostat and humidity control with an explicit safety cutoff."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_ENTITY_ID, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util.unit_conversion import TemperatureConverter

from .const import (
    CONF_ENABLED,
    CONF_FAN,
    CONF_HEATER,
    CONF_HUMIDITY_HYSTERESIS,
    CONF_HUMIDITY_SENSOR,
    CONF_MAX_HUMIDITY,
    CONF_MAX_TEMPERATURE,
    CONF_TEMPERATURE_HYSTERESIS,
    CONF_TEMPERATURE_SENSOR,
    CONF_TARGET_TEMPERATURE,
    DOMAIN,
    UPDATE_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)


class TerrariumCoordinator(DataUpdateCoordinator[dict]):
    """Read sensors and switch the selected heater and fan."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=UPDATE_INTERVAL,
            config_entry=entry,
        )
        self.entry = entry
        self.settings = {**entry.data, **entry.options}
        self.enabled = self.settings.get(CONF_ENABLED, True)

    async def _async_update_data(self) -> dict:
        """Apply one control cycle and publish its status."""
        if not self.enabled:
            await self._set_output(CONF_HEATER, False)
            await self._set_output(CONF_FAN, False)
            return {"status": "paused", "temperature": None, "humidity": None, "reason": "Controller is paused"}

        temperature = self._temperature_celsius()
        humidity = self._humidity()
        if temperature is None:
            await self._set_output(CONF_HEATER, False)
            await self._set_output(CONF_FAN, False)
            return {"status": "sensor unavailable", "temperature": None, "humidity": humidity, "reason": "Temperature sensor is missing or unavailable; outputs are off"}

        target = float(self.settings[CONF_TARGET_TEMPERATURE])
        temp_band = float(self.settings[CONF_TEMPERATURE_HYSTERESIS])
        max_temp = float(self.settings[CONF_MAX_TEMPERATURE])
        max_humidity = float(self.settings[CONF_MAX_HUMIDITY])
        humidity_band = float(self.settings[CONF_HUMIDITY_HYSTERESIS])
        heater_state = self._is_on(self.settings[CONF_HEATER])
        fan_state = self._is_on(self.settings[CONF_FAN])
        overheating = temperature >= max_temp

        if overheating:
            heater_on = False
        elif temperature <= target - temp_band:
            heater_on = True
        elif temperature >= target + temp_band:
            heater_on = False
        else:
            heater_on = heater_state

        humidity_request = False
        if humidity is not None:
            if fan_state:
                humidity_request = humidity > max_humidity - humidity_band
            else:
                humidity_request = humidity >= max_humidity

        fan_on = overheating or temperature >= target + temp_band or humidity_request
        # When humidity or temperature calls for ventilation, pause heating.
        if fan_on:
            heater_on = False

        success = await self._set_output(CONF_HEATER, heater_on)
        success = await self._set_output(CONF_FAN, fan_on) and success

        if overheating and not success:
            status, reason = "safety control error", f"Temperature reached {max_temp:g} °C; heat was commanded off, but ventilation did not respond"
        elif overheating:
            status, reason = "safety ventilation", f"Temperature reached the configured {max_temp:g} °C cutoff; heat is off and ventilation is on"
        elif not success:
            status, reason = "control error", "A device service call failed; check the selected entities and Home Assistant logs"
        elif fan_on and humidity_request and temperature < target + temp_band:
            status, reason = "ventilating", "Humidity is above its configured maximum; the mister is not installed and low humidity cannot be corrected"
        elif fan_on:
            status, reason = "ventilating", "Ventilation is cooling the enclosure"
        elif heater_on:
            status, reason = "heating", "Temperature is below the configured heating band"
        elif humidity is None:
            status, reason = "humidity sensor unavailable", "Temperature control is active; humidity ventilation is suspended until the humidity sensor reports a valid value"
        elif humidity < max_humidity - humidity_band:
            status, reason = "holding", "Temperature is in range; humidity is below the fan ventilation threshold"
        else:
            status, reason = "holding", "Temperature is in range"

        return {
            "status": status,
            "temperature": temperature,
            "humidity": humidity,
            "heater_on": heater_on,
            "fan_on": fan_on,
            "reason": reason,
            "temperature_target": target,
            "temperature_safety_cutoff": max_temp,
            "humidity_maximum": max_humidity,
        }

    def _temperature_celsius(self) -> float | None:
        """Read the selected temperature sensor, normalized to Celsius."""
        entity_id = self.settings[CONF_TEMPERATURE_SENSOR]
        state = self.hass.states.get(entity_id)
        value = self._number(state.state if state else None)
        if value is None:
            return None
        unit = (state.attributes.get("unit_of_measurement") if state else None) or UnitOfTemperature.CELSIUS
        if unit == UnitOfTemperature.FAHRENHEIT:
            value = TemperatureConverter.convert(
                value, UnitOfTemperature.FAHRENHEIT, UnitOfTemperature.CELSIUS
            )
        elif unit != UnitOfTemperature.CELSIUS:
            _LOGGER.warning("Terrarium temperature sensor %s reports unexpected unit %s", entity_id, unit)
            return None
        return float(value)

    def _humidity(self) -> float | None:
        """Read relative humidity in percent."""
        state = self.hass.states.get(self.settings[CONF_HUMIDITY_SENSOR])
        value = self._number(state.state if state else None)
        if value is None or not 0 <= value <= 100:
            return None
        return value

    @staticmethod
    def _number(value: str | None) -> float | None:
        """Convert an entity state to a finite number."""
        if value in (None, "unknown", "unavailable", "none", ""):
            return None
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        return number if number == number and abs(number) != float("inf") else None

    def _is_on(self, key: str) -> bool:
        state = self.hass.states.get(self.settings[key])
        return bool(state and state.state == "on")

    async def _set_output(self, key: str, turn_on: bool) -> bool:
        """Call the selected switch or fan service only when needed."""
        entity_id = self.settings[key]
        current = self.hass.states.get(entity_id)
        if current is None or current.state in ("unknown", "unavailable"):
            _LOGGER.warning("Terrarium output %s is unavailable", entity_id)
            return False
        if (current.state == "on") == turn_on:
            return True
        domain = entity_id.split(".", 1)[0]
        if domain not in ("switch", "fan"):
            _LOGGER.error("Terrarium output %s must be a switch or fan entity", entity_id)
            return False
        try:
            await self.hass.services.async_call(
                domain,
                "turn_on" if turn_on else "turn_off",
                {ATTR_ENTITY_ID: entity_id},
                blocking=True,
            )
        except HomeAssistantError:
            _LOGGER.exception("Unable to control terrarium output %s", entity_id)
            return False
        return True

    async def async_set_enabled(self, enabled: bool) -> None:
        """Enable or pause control and persist that choice."""
        self.enabled = enabled
        self.settings[CONF_ENABLED] = enabled
        options = {**self.entry.options, CONF_ENABLED: enabled}
        self.hass.config_entries.async_update_entry(self.entry, options=options)
        await self.async_refresh()

    async def async_shutdown(self) -> None:
        """Cancel scheduled coordinator work."""
        await super().async_shutdown()

    async def async_prepare_unload(self) -> None:
        """Leave both outputs off when the user removes the integration."""
        self.enabled = False
        await self._set_output(CONF_HEATER, False)
        await self._set_output(CONF_FAN, False)
