"""Periodic thermostat and humidity control with an explicit safety cutoff."""

from __future__ import annotations

import logging
from datetime import time

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_ENTITY_ID, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import TemperatureConverter

from .const import (
    CONF_ENABLED,
    CONF_FAN,
    CONF_HEATER,
    CONF_HUMIDITY_HYSTERESIS,
    CONF_HUMIDITY_SENSOR,
    CONF_MAX_HUMIDITY,
    CONF_MAX_TEMPERATURE,
    CONF_NIGHT_END,
    CONF_NIGHT_MODE_ENABLED,
    CONF_NIGHT_START,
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
        self.night_mode_enabled = self.settings.get(CONF_NIGHT_MODE_ENABLED, True)

    async def _async_update_data(self) -> dict:
        """Apply one control cycle and publish its status."""
        temperature = self._temperature_celsius()
        humidity = self._humidity()
        target = float(self.settings[CONF_TARGET_TEMPERATURE])
        temp_band = float(self.settings[CONF_TEMPERATURE_HYSTERESIS])
        max_temp = float(self.settings[CONF_MAX_TEMPERATURE])
        max_humidity = float(self.settings[CONF_MAX_HUMIDITY])
        humidity_band = float(self.settings[CONF_HUMIDITY_HYSTERESIS])
        night_start = time.fromisoformat(self.settings.get(CONF_NIGHT_START, "22:00:00"))
        night_end = time.fromisoformat(self.settings.get(CONF_NIGHT_END, "06:00:00"))
        local_time = dt_util.now().time().replace(tzinfo=None)
        night_schedule_active = (
            night_start <= local_time < night_end
            if night_start < night_end
            else local_time >= night_start or local_time < night_end
        )
        night_mode_active = self.night_mode_enabled and night_schedule_active
        minimum_temperature = target - temp_band
        upper_temperature = target + temp_band
        humidity_fan_stop = max_humidity - humidity_band
        details = {
            "automatic_control_enabled": self.enabled,
            "temperature": temperature,
            "temperature_unit": "°C",
            "humidity": humidity,
            "humidity_unit": "%RH",
            "temperature_sensor_valid": temperature is not None,
            "humidity_sensor_valid": humidity is not None,
            "temperature_sensor_entity": self.settings[CONF_TEMPERATURE_SENSOR],
            "humidity_sensor_entity": self.settings[CONF_HUMIDITY_SENSOR],
            "heater_entity": self.settings[CONF_HEATER],
            "fan_entity": self.settings[CONF_FAN],
            "temperature_target": target,
            "temperature_minimum_threshold": minimum_temperature,
            "temperature_upper_threshold": upper_temperature,
            "temperature_deadband": temp_band,
            "temperature_safety_cutoff": max_temp,
            "humidity_maximum": max_humidity,
            "humidity_fan_start_threshold": max_humidity,
            "humidity_fan_stop_threshold": humidity_fan_stop,
            "humidity_deadband": humidity_band,
            "night_mode_enabled": self.night_mode_enabled,
            "night_mode_active": night_mode_active,
            "night_mode_start": night_start.isoformat(),
            "night_mode_end": night_end.isoformat(),
            "control_interval_seconds": int(UPDATE_INTERVAL.total_seconds()),
        }
        if not self.enabled:
            await self._set_output(CONF_HEATER, False)
            await self._set_output(CONF_FAN, False)
            return {
                **details,
                "status": "paused",
                "reason": "Controller is paused; both controlled outputs are commanded off",
                "heater_reason": "Automatic control is paused",
                "fan_reason": "Automatic control is paused",
                "humidity_reason": "Automatic control is paused",
                "heater_requested": False,
                "fan_requested": False,
                "heater_state_reported": self._is_on(CONF_HEATER),
                "fan_state_reported": self._is_on(CONF_FAN),
            }

        if temperature is None:
            await self._set_output(CONF_HEATER, False)
            await self._set_output(CONF_FAN, False)
            return {
                **details,
                "status": "sensor unavailable",
                "reason": "Temperature sensor is missing, unavailable, or reports an unsupported unit; both outputs are commanded off",
                "heater_reason": "Temperature reading is unavailable, so the heater is commanded off",
                "fan_reason": "Temperature reading is unavailable, so ventilation is commanded off",
                "humidity_reason": "Humidity reading is shown when available, but automatic ventilation is paused because temperature is unavailable",
                "heater_requested": False,
                "fan_requested": False,
                "heater_state_reported": self._is_on(CONF_HEATER),
                "fan_state_reported": self._is_on(CONF_FAN),
            }

        heater_state = self._is_on(CONF_HEATER)
        fan_state = self._is_on(CONF_FAN)
        overheating = temperature >= max_temp
        below_minimum = temperature <= minimum_temperature

        # Determine heating independently from humidity ventilation.
        # Humidity fan requests must not turn off heating. Safety cutoff and
        # upper-temperature thresholds remain valid reasons to turn heating off.
        if overheating:
            heater_on = False
        elif below_minimum:
            heater_on = True
        elif temperature >= upper_temperature:
            heater_on = False
        else:
            heater_on = heater_state

        humidity_request = False
        if humidity is not None:
            if fan_state:
                humidity_request = humidity > humidity_fan_stop
            else:
                humidity_request = humidity >= max_humidity

        temperature_cooling_request = temperature >= upper_temperature
        fan_demand = overheating or temperature_cooling_request or humidity_request
        fan_on = overheating or (fan_demand and not night_mode_active)
        # The fan is evaluated independently. Safety or upper-temperature cooling
        # still turns heating off through the heater logic above; a humidity fan
        # request alone must not disable heating.

        fan_reasons = []
        if overheating:
            fan_reasons.append("maximum safety temperature reached")
        elif temperature_cooling_request:
            fan_reasons.append("temperature is above the upper control threshold")
        if humidity_request:
            fan_reasons.append("humidity is above the fan start threshold")
        if not fan_reasons:
            fan_reasons.append(
                "humidity reading is unavailable; fan is not needed for temperature"
                if humidity is None
                else "fan is not currently needed"
            )
        if night_mode_active and not overheating:
            fan_reasons = [
                "night mode is active; ventilation is suppressed"
                + (f" despite demand for {', '.join(fan_reasons)}" if fan_demand else "")
            ]

        if humidity is None:
            humidity_reason = "Humidity control is suspended because its sensor is unavailable or out of range"
        elif humidity_request:
            humidity_reason = "Humidity has reached the fan start threshold or has not yet fallen to the fan stop threshold"
        elif humidity < humidity_fan_stop:
            humidity_reason = "Humidity is below the fan stop threshold"
        else:
            humidity_reason = "Humidity is between the fan start and stop thresholds"
        if night_mode_active and humidity_request and not overheating:
            humidity_reason += "; night mode is suppressing ventilation"

        if overheating:
            heater_reason = "Heater is off because the maximum safety temperature was reached"
        elif below_minimum:
            heater_reason = "Temperature is at or below the minimum heating threshold; heating stays on even while the fan runs"
        elif temperature >= upper_temperature:
            heater_reason = "Heater is off above the upper temperature threshold"
        elif humidity_request:
            # A humidity fan request does not participate in heater hysteresis.
            heater_reason = (
                "Temperature is in the deadband; the heater keeps its previous on state while the humidity fan runs"
                if heater_state
                else "Temperature is in the deadband; the heater keeps its previous off state while the humidity fan runs"
            )
        elif heater_state:
            heater_reason = "Temperature is in the deadband; the heater keeps its previous on state"
        else:
            heater_reason = "Temperature is in the deadband; the heater keeps its previous off state"

        success = await self._set_output(CONF_HEATER, heater_on)
        success = await self._set_output(CONF_FAN, fan_on) and success

        if overheating and not success:
            status, reason = "safety control error", f"Temperature reached {max_temp:g} °C; heat was commanded off, but ventilation did not respond"
        elif overheating:
            status, reason = "safety ventilation", f"Temperature reached the configured {max_temp:g} °C cutoff; heat is off and ventilation is on"
        elif not success:
            status, reason = "control error", "A device service call failed; check the selected entities and Home Assistant logs"
        elif night_mode_active:
            status, reason = "night mode", "Night mode is active; ventilation is off except when the maximum-temperature safety cutoff is reached"
        elif heater_on and fan_on and below_minimum:
            status, reason = "heating and ventilating", "Temperature is at or below the minimum heating threshold, so the heater stays on while the fan responds to its cooling or humidity request"
        elif heater_on and fan_on:
            status, reason = "heating and ventilating", "Temperature is in the deadband, so the heater keeps its previous state independently of the humidity fan request"
        elif fan_on and humidity_request and temperature < target + temp_band:
            status, reason = "ventilating", "Humidity is above its configured maximum; the mister is not installed and low humidity cannot be corrected"
        elif fan_on:
            status, reason = "ventilating", "Ventilation is cooling the enclosure"
        elif heater_on:
            status, reason = "heating", "Temperature is below the configured heating band"
        elif humidity is None:
            status, reason = "humidity sensor unavailable", "Temperature control is active; humidity ventilation is suspended until the humidity sensor reports a valid value"
        elif humidity < humidity_fan_stop:
            status, reason = "holding", "Temperature is in range; humidity is below the fan ventilation threshold"
        else:
            status, reason = "holding", "Temperature is in range"

        return {
            **details,
            "status": status,
            "heater_on": heater_on,
            "fan_on": fan_on,
            "reason": reason,
            "heater_reason": heater_reason,
            "fan_reason": "; ".join(fan_reasons),
            "humidity_reason": humidity_reason,
            "heater_requested": heater_on,
            "fan_requested": fan_on,
            "heater_state_reported": self._is_on(CONF_HEATER),
            "fan_state_reported": self._is_on(CONF_FAN),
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

    async def async_set_night_mode_enabled(self, enabled: bool) -> None:
        """Enable or disable the scheduled night mode and persist that choice."""
        self.night_mode_enabled = enabled
        self.settings[CONF_NIGHT_MODE_ENABLED] = enabled
        options = {**self.entry.options, CONF_NIGHT_MODE_ENABLED: enabled}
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
