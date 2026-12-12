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
    CONF_MISTER,
    CONF_MAX_HUMIDITY,
    CONF_MAX_TEMPERATURE,
    CONF_MIN_FAN_TEMPERATURE,
    CONF_MIN_HUMIDITY,
    CONF_NAME,
    CONF_NIGHT_END,
    CONF_NIGHT_MODE_ENABLED,
    CONF_NIGHT_START,
    CONF_TEMPERATURE_HYSTERESIS,
    CONF_TEMPERATURE_SENSOR,
    CONF_TARGET_TEMPERATURE,
    CONF_TARGET_HUMIDITY,
    DOMAIN,
    UPDATE_INTERVAL,
)
from .fan_control import should_run_fan
from .humidity_control import should_run_mister

_LOGGER = logging.getLogger(__name__)


class TerrariumCoordinator(DataUpdateCoordinator[dict]):
    """Read sensors and control the selected heater, fan, and optional mister."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=UPDATE_INTERVAL,
            config_entry=entry,
        )
        self.entry = entry
        self.number_entity_ids: dict[str, str | None] = {}
        self.set_settings({**entry.data, **entry.options})

    def set_settings(self, settings: dict) -> None:
        """Apply entry settings and supply defaults for older entries."""
        self.settings = dict(settings)
        maximum_temperature = float(self.settings[CONF_MAX_TEMPERATURE])
        self.settings.setdefault(
            CONF_MIN_FAN_TEMPERATURE,
            min(18.0, max(0.0, maximum_temperature - 0.5)),
        )
        maximum_humidity = float(self.settings[CONF_MAX_HUMIDITY])
        humidity_band = float(self.settings[CONF_HUMIDITY_HYSTERESIS])
        self.settings.setdefault(CONF_MISTER, "")
        self.settings.setdefault(
            CONF_MIN_HUMIDITY, max(0.0, maximum_humidity - humidity_band)
        )
        self.settings.setdefault(
            CONF_TARGET_HUMIDITY,
            (self.settings[CONF_MIN_HUMIDITY] + maximum_humidity) / 2,
        )
        self.enabled = self.settings.get(CONF_ENABLED, True)
        self.night_mode_enabled = self.settings.get(CONF_NIGHT_MODE_ENABLED, True)

    async def _async_update_data(self) -> dict:
        """Apply one control cycle and publish its status."""
        temperature = self._temperature_celsius()
        humidity = self._humidity()
        target = float(self.settings[CONF_TARGET_TEMPERATURE])
        temp_band = float(self.settings[CONF_TEMPERATURE_HYSTERESIS])
        max_temp = float(self.settings[CONF_MAX_TEMPERATURE])
        minimum_fan_temperature = float(self.settings[CONF_MIN_FAN_TEMPERATURE])
        min_humidity = float(self.settings[CONF_MIN_HUMIDITY])
        target_humidity = float(self.settings[CONF_TARGET_HUMIDITY])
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
            "controller_domain": DOMAIN,
            "controller_name": self.settings[CONF_NAME],
            "temperature_sensor_entity": self.settings[CONF_TEMPERATURE_SENSOR],
            "humidity_sensor_entity": self.settings[CONF_HUMIDITY_SENSOR],
            "temperature_target_entity": self.number_entity_ids.get(
                "temperature_target_entity"
            ),
            "humidity_target_entity": self.number_entity_ids.get(
                "humidity_target_entity"
            ),
            "heater_entity": self.settings[CONF_HEATER],
            "fan_entity": self.settings[CONF_FAN],
            "mister_entity": self.settings[CONF_MISTER] or None,
            "temperature_target": target,
            "temperature_minimum_threshold": minimum_temperature,
            "temperature_upper_threshold": upper_temperature,
            "temperature_deadband": temp_band,
            "temperature_safety_cutoff": max_temp,
            "fan_minimum_temperature": minimum_fan_temperature,
            "humidity_minimum": min_humidity,
            "humidity_target": target_humidity,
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
            await self._set_output(CONF_MISTER, False)
            return {
                **details,
                "status": "paused",
                "reason": "Controller is paused; all configured outputs are commanded off",
                "heater_reason": "Automatic control is paused",
                "fan_reason": "Automatic control is paused",
                "mister_reason": "Automatic control is paused",
                "humidity_reason": "Automatic control is paused",
                "heater_requested": False,
                "fan_requested": False,
                "mister_requested": False,
                "heater_state_reported": self._is_on(CONF_HEATER),
                "fan_state_reported": self._is_on(CONF_FAN),
                "mister_state_reported": self._is_on(CONF_MISTER),
            }

        if temperature is None:
            await self._set_output(CONF_HEATER, False)
            await self._set_output(CONF_FAN, False)
            await self._set_output(CONF_MISTER, False)
            return {
                **details,
                "status": "sensor unavailable",
                "reason": "Temperature sensor is missing, unavailable, or reports an unsupported unit; all configured outputs are commanded off",
                "heater_reason": "Temperature reading is unavailable, so the heater is commanded off",
                "fan_reason": "Temperature reading is unavailable, so ventilation is commanded off",
                "mister_reason": "Temperature reading is unavailable, so humidity control is suspended",
                "humidity_reason": "Humidity reading is shown when available, but automatic humidity control is paused because temperature is unavailable",
                "heater_requested": False,
                "fan_requested": False,
                "mister_requested": False,
                "heater_state_reported": self._is_on(CONF_HEATER),
                "fan_state_reported": self._is_on(CONF_FAN),
                "mister_state_reported": self._is_on(CONF_MISTER),
            }

        heater_state = self._is_on(CONF_HEATER)
        fan_state = self._is_on(CONF_FAN)
        mister_state = self._is_on(CONF_MISTER)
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
        fan_temperature_blocked = temperature < minimum_fan_temperature
        fan_on = should_run_fan(
            temperature,
            minimum_fan_temperature,
            overheating,
            temperature_cooling_request,
            humidity_request,
            night_mode_active,
        )
        mister_on = bool(self.settings[CONF_MISTER]) and should_run_mister(
            humidity,
            mister_state,
            min_humidity,
            target_humidity,
            max_humidity,
            temperature_safety_cutoff_reached=overheating,
        )
        # The fan is evaluated independently. Safety or upper-temperature cooling
        # still turns heating off through the heater logic above; a humidity fan
        # request alone must not disable heating.

        fan_reasons = []
        if fan_temperature_blocked:
            fan_reasons.append(
                f"temperature is below the minimum fan temperature of {minimum_fan_temperature:g} °C; fan activation is blocked"
            )
        elif overheating:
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
        if night_mode_active and not overheating and not fan_temperature_blocked:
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
        if fan_temperature_blocked and humidity_request:
            humidity_reason += (
                f"; fan ventilation is blocked below {minimum_fan_temperature:g} °C"
            )
        if night_mode_active and humidity_request and not overheating:
            humidity_reason += "; night mode is suppressing ventilation"

        if not self.settings[CONF_MISTER]:
            mister_reason = "No mister entity is configured"
        elif overheating:
            mister_reason = "Maximum safety temperature reached; the mister is commanded off"
        elif humidity is None:
            mister_reason = "Humidity reading is unavailable, so the mister is commanded off"
        elif humidity >= max_humidity:
            mister_reason = "Maximum humidity reached; the mister is commanded off"
        elif mister_on:
            mister_reason = "Humidity is below target; the mister stays on until target humidity is reached"
        else:
            mister_reason = "Humidity is at or above the mister start threshold"

        if overheating:
            heater_reason = "Heater is off because the maximum safety temperature was reached"
        elif below_minimum:
            heater_reason = "Temperature is at or below the minimum heating threshold; heating stays on even while the fan runs"
        elif temperature >= upper_temperature:
            heater_reason = "Heater is off above the upper temperature threshold"
        elif humidity_request and fan_temperature_blocked:
            heater_reason = (
                "Temperature is in the deadband; the heater keeps its previous on state while the fan is blocked by its minimum temperature"
                if heater_state
                else "Temperature is in the deadband; the heater keeps its previous off state while the fan is blocked by its minimum temperature"
            )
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
        success = await self._set_output(CONF_MISTER, mister_on) and success

        if overheating and not success:
            status, reason = "safety control error", f"Temperature reached {max_temp:g} °C; one or more configured outputs did not respond"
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
        elif heater_on and mister_on:
            status, reason = "heating and humidifying", "Temperature control is heating while the mister raises humidity toward its target"
        elif mister_on:
            status, reason = "humidifying", "The mister is raising humidity toward its configured target"
        elif fan_on and humidity_request and temperature < target + temp_band:
            status, reason = "ventilating", "Humidity is above its configured maximum; ventilation is reducing humidity"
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
            "mister_reason": mister_reason,
            "heater_requested": heater_on,
            "fan_requested": fan_on,
            "mister_requested": mister_on,
            "heater_state_reported": self._is_on(CONF_HEATER),
            "fan_state_reported": self._is_on(CONF_FAN),
            "mister_state_reported": self._is_on(CONF_MISTER),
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
        entity_id = self.settings.get(key)
        if not entity_id:
            return False
        state = self.hass.states.get(entity_id)
        return bool(state and state.state == "on")

    async def _set_output(self, key: str, turn_on: bool) -> bool:
        """Call the selected switch or fan service only when needed."""
        entity_id = self.settings.get(key)
        if not entity_id:
            return key == CONF_MISTER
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

    async def async_set_setting(self, key: str, value: float) -> None:
        """Persist a setting after checking that its related limits remain valid."""
        updated = {**self.settings, key: value}
        if float(updated[CONF_MAX_TEMPERATURE]) <= (
            float(updated[CONF_TARGET_TEMPERATURE])
            + float(updated[CONF_TEMPERATURE_HYSTERESIS])
        ):
            raise HomeAssistantError(
                "Maximum safe temperature must exceed target temperature plus deadband"
            )
        if float(updated[CONF_MIN_FAN_TEMPERATURE]) >= float(
            updated[CONF_MAX_TEMPERATURE]
        ):
            raise HomeAssistantError(
                "Minimum fan temperature must be below maximum safe temperature"
            )
        if not (
            float(updated[CONF_MIN_HUMIDITY])
            < float(updated[CONF_TARGET_HUMIDITY])
            < float(updated[CONF_MAX_HUMIDITY])
        ):
            raise HomeAssistantError(
                "Humidity settings must satisfy minimum < target < maximum"
            )
        self.settings[key] = value
        options = {**self.entry.options, key: value}
        self.hass.config_entries.async_update_entry(self.entry, options=options)
        await self.async_refresh()

    async def async_shutdown(self) -> None:
        """Cancel scheduled coordinator work."""
        await super().async_shutdown()

    async def async_prepare_unload(self) -> None:
        """Leave all configured outputs off when the user removes the integration."""
        self.enabled = False
        await self._set_output(CONF_HEATER, False)
        await self._set_output(CONF_FAN, False)
        await self._set_output(CONF_MISTER, False)
