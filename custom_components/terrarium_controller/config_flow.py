"""UI configuration for Terrarium Controller."""

from __future__ import annotations

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    CONF_ENABLED,
    CONF_FAN,
    CONF_HEATER,
    CONF_HUMIDITY_HYSTERESIS,
    CONF_HUMIDITY_SENSOR,
    CONF_MAX_HUMIDITY,
    CONF_MAX_TEMPERATURE,
    CONF_NAME,
    CONF_NIGHT_END,
    CONF_NIGHT_MODE_ENABLED,
    CONF_NIGHT_START,
    CONF_TEMPERATURE_HYSTERESIS,
    CONF_TEMPERATURE_SENSOR,
    CONF_TARGET_TEMPERATURE,
    DOMAIN,
)


def _schema(defaults: dict) -> vol.Schema:
    """Return a form that selects the user's entities and control limits."""
    def required(key: str, fallback=None):
        if key in defaults:
            return vol.Required(key, default=defaults[key])
        if fallback is not None:
            return vol.Required(key, default=fallback)
        return vol.Required(key)

    return vol.Schema(
        {
            required(CONF_NAME, "Terrarium"): selector.TextSelector(),
            required(CONF_TEMPERATURE_SENSOR): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="sensor", device_class="temperature")
            ),
            required(CONF_HUMIDITY_SENSOR): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="sensor", device_class="humidity")
            ),
            required(CONF_HEATER): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="switch")
            ),
            required(CONF_FAN): selector.EntitySelector(
                selector.EntitySelectorConfig(domain=["fan", "switch"])
            ),
            required(CONF_TARGET_TEMPERATURE): selector.NumberSelector(
                selector.NumberSelectorConfig(min=0, max=60, step=0.5, unit_of_measurement="°C", mode=selector.NumberSelectorMode.BOX)
            ),
            required(CONF_TEMPERATURE_HYSTERESIS): selector.NumberSelector(
                selector.NumberSelectorConfig(min=0.2, max=10, step=0.1, unit_of_measurement="°C", mode=selector.NumberSelectorMode.BOX)
            ),
            required(CONF_MAX_TEMPERATURE): selector.NumberSelector(
                selector.NumberSelectorConfig(min=1, max=70, step=0.5, unit_of_measurement="°C", mode=selector.NumberSelectorMode.BOX)
            ),
            required(CONF_MAX_HUMIDITY): selector.NumberSelector(
                selector.NumberSelectorConfig(min=1, max=100, step=1, unit_of_measurement="%", mode=selector.NumberSelectorMode.BOX)
            ),
            required(CONF_HUMIDITY_HYSTERESIS): selector.NumberSelector(
                selector.NumberSelectorConfig(min=1, max=30, step=1, unit_of_measurement="%", mode=selector.NumberSelectorMode.BOX)
            ),
            required(CONF_NIGHT_START, "22:00:00"): selector.TimeSelector(),
            required(CONF_NIGHT_END, "06:00:00"): selector.TimeSelector(),
        }
    )


class ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Set up a terrarium controller from Home Assistant's UI."""

    VERSION = 1

    async def async_step_user(self, user_input: dict | None = None):
        """Collect sensor, switch, and target settings."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if user_input[CONF_NIGHT_START] == user_input[CONF_NIGHT_END]:
                errors["base"] = "night_times_must_differ"
            elif user_input[CONF_MAX_TEMPERATURE] <= user_input[CONF_TARGET_TEMPERATURE] + user_input[CONF_TEMPERATURE_HYSTERESIS]:
                errors["base"] = "safety_limit_must_exceed_target"
            else:
                return self.async_create_entry(title=user_input[CONF_NAME], data=user_input)
        return self.async_show_form(step_id="user", data_schema=_schema(user_input or {}), errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: config_entries.ConfigEntry):
        """Allow later changes from the integration's Configure button."""
        return TerrariumOptionsFlow()


class TerrariumOptionsFlow(config_entries.OptionsFlow):
    """Edit entities and control limits after setup."""

    async def async_step_init(self, user_input: dict | None = None):
        """Update the controller's settings."""
        defaults = {**self.config_entry.data, **self.config_entry.options}
        if user_input is not None:
            user_input[CONF_ENABLED] = defaults.get(CONF_ENABLED, True)
            user_input[CONF_NIGHT_MODE_ENABLED] = defaults.get(CONF_NIGHT_MODE_ENABLED, True)
            if user_input[CONF_NIGHT_START] == user_input[CONF_NIGHT_END]:
                return self.async_show_form(
                    step_id="init",
                    data_schema=_schema(defaults),
                    errors={"base": "night_times_must_differ"},
                )
            if user_input[CONF_MAX_TEMPERATURE] <= user_input[CONF_TARGET_TEMPERATURE] + user_input[CONF_TEMPERATURE_HYSTERESIS]:
                return self.async_show_form(
                    step_id="init",
                    data_schema=_schema(defaults),
                    errors={"base": "safety_limit_must_exceed_target"},
                )
            return self.async_create_entry(title="", data=user_input)
        return self.async_show_form(step_id="init", data_schema=_schema(defaults))
