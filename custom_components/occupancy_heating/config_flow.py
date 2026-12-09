"""Configuration flow for Occupancy Heating."""

from __future__ import annotations

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    CONF_CENTRAL_HEATING,
    CONF_MIN_CYCLE_MINUTES,
    CONF_NAME,
    CONF_OCCUPANCY_SENSOR,
    CONF_TRV,
    DEFAULT_MIN_CYCLE_MINUTES,
    DOMAIN,
    MAX_CYCLE_MINUTES,
    MIN_CYCLE_MINUTES,
)


def _schema(defaults: dict) -> vol.Schema:
    """Create one room's configuration form."""
    def required(key: str, fallback: object = None) -> vol.Required:
        if key in defaults:
            return vol.Required(key, default=defaults[key])
        if fallback is not None:
            return vol.Required(key, default=fallback)
        return vol.Required(key)

    return vol.Schema(
        {
            required(CONF_NAME, "Room"): selector.TextSelector(),
            required(CONF_OCCUPANCY_SENSOR): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="binary_sensor")
            ),
            required(CONF_CENTRAL_HEATING): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="climate")
            ),
            required(CONF_TRV): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="climate")
            ),
            required(
                CONF_MIN_CYCLE_MINUTES, DEFAULT_MIN_CYCLE_MINUTES
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=MIN_CYCLE_MINUTES,
                    max=MAX_CYCLE_MINUTES,
                    step=1,
                    unit_of_measurement="min",
                    mode=selector.NumberSelectorMode.BOX,
                )
            ),
        }
    )


class ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Set up one occupancy-controlled heating room per integration entry."""

    VERSION = 1

    async def async_step_user(self, user_input: dict | None = None):
        """Collect the occupancy sensor, central climate, and room TRV."""
        if user_input is not None:
            return self.async_create_entry(
                title=user_input[CONF_NAME],
                data=user_input,
            )
        return self.async_show_form(step_id="user", data_schema=_schema({}))

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: config_entries.ConfigEntry):
        """Allow room settings and the cycle interval to be changed later."""
        return OccupancyHeatingOptionsFlow()


class OccupancyHeatingOptionsFlow(config_entries.OptionsFlow):
    """Edit a configured room."""

    async def async_step_init(self, user_input: dict | None = None):
        """Save updated room settings."""
        defaults = {**self.config_entry.data, **self.config_entry.options}
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)
        return self.async_show_form(step_id="init", data_schema=_schema(defaults))
