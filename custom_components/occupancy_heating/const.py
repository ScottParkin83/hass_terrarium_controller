"""Constants for Occupancy Heating."""

from datetime import timedelta

from homeassistant.const import Platform

DOMAIN = "occupancy_heating"
PLATFORMS = [Platform.SENSOR]
UPDATE_INTERVAL = timedelta(seconds=15)

CONF_NAME = "name"
CONF_OCCUPANCY_SENSOR = "occupancy_sensor"
CONF_CENTRAL_HEATING = "central_heating"
CONF_TRV = "trv"
CONF_MIN_CYCLE_MINUTES = "minimum_cycle_minutes"

DEFAULT_MIN_CYCLE_MINUTES = 15
MIN_CYCLE_MINUTES = 1
MAX_CYCLE_MINUTES = 240
