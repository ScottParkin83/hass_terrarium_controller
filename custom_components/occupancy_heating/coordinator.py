"""Coordinate occupancy-aware TRV control for one room."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .const import (
    CONF_CENTRAL_HEATING,
    CONF_MIN_CYCLE_MINUTES,
    CONF_NAME,
    CONF_OCCUPANCY_SENSOR,
    CONF_TRV,
    DEFAULT_MIN_CYCLE_MINUTES,
    DOMAIN,
    UPDATE_INTERVAL,
)
from .control import determine_target_mode, minimum_cycle_remaining

_LOGGER = logging.getLogger(__name__)


class OccupancyHeatingCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Read room occupancy and central heating state, then control its TRV."""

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
        self._store = Store(hass, 1, f"{DOMAIN}_{entry.entry_id}")
        self._state_loaded = False
        self._last_command_at: datetime | None = None
        self._last_heating_active: bool | None = None
        self._waiting_for_heating_change = False
        self._heating_wait_released = False

    async def _async_update_data(self) -> dict[str, Any]:
        """Evaluate the room and apply at most one cycle-limited TRV change."""
        if not self._state_loaded:
            await self._async_load_control_state()

        occupancy_entity = self.settings[CONF_OCCUPANCY_SENSOR]
        heating_entity = self.settings[CONF_CENTRAL_HEATING]
        trv_entity = self.settings[CONF_TRV]
        occupancy_state = self.hass.states.get(occupancy_entity)
        heating_state = self.hass.states.get(heating_entity)
        trv_state = self.hass.states.get(trv_entity)

        occupied = occupancy_state.state == "on" if occupancy_state else None
        heating_action = (
            heating_state.attributes.get("hvac_action") if heating_state else None
        )
        if heating_action in (None, "unknown", "unavailable"):
            heating_active = None
        else:
            heating_active = heating_action == "heating"
        trv_mode = trv_state.state if trv_state else None

        details: dict[str, Any] = {
            "room": self.settings[CONF_NAME],
            "occupancy_sensor": occupancy_entity,
            "occupied": occupied,
            "central_heating_entity": heating_entity,
            "central_heating_action": heating_action,
            "central_heating_active": heating_active,
            "trv_entity": trv_entity,
            "trv_mode_reported": trv_mode,
            "trv_mode_requested": None,
            "minimum_cycle_minutes": int(
                self.settings.get(CONF_MIN_CYCLE_MINUTES, DEFAULT_MIN_CYCLE_MINUTES)
            ),
            "minimum_cycle_wait_remaining_seconds": 0,
            "waiting_for_heating_change": self._waiting_for_heating_change,
        }

        if occupied is None:
            return self._unavailable_data(
                details,
                "The occupancy sensor entity is missing",
            )
        if occupancy_state.state not in ("on", "off"):
            return self._unavailable_data(
                details,
                f"Occupancy sensor reports {occupancy_state.state}",
            )
        if heating_active is None:
            return self._unavailable_data(
                details,
                "The central climate entity has no valid hvac_action",
            )
        if trv_mode in (None, "unknown", "unavailable"):
            return self._unavailable_data(details, "The TRV climate entity is unavailable")

        previous_heating_active = self._last_heating_active
        heating_changed = (
            previous_heating_active is not None
            and heating_active != previous_heating_active
        )
        decision = determine_target_mode(
            heating_active=heating_active,
            occupied=occupied,
            current_mode=trv_mode,
            heating_changed=heating_changed,
            waiting_for_heating_change=self._waiting_for_heating_change,
            heating_wait_released=self._heating_wait_released,
        )
        state_changed = (
            previous_heating_active != heating_active
            or decision.waiting_for_heating_change != self._waiting_for_heating_change
            or decision.heating_wait_released != self._heating_wait_released
        )
        self._last_heating_active = heating_active
        self._waiting_for_heating_change = decision.waiting_for_heating_change
        self._heating_wait_released = decision.heating_wait_released
        if state_changed:
            await self._async_save_control_state()

        details["waiting_for_heating_change"] = self._waiting_for_heating_change
        details["trv_mode_requested"] = decision.desired_mode
        if decision.desired_mode is None:
            return {**details, "status": "waiting for heating change", "reason": decision.reason}

        if decision.desired_mode == trv_mode:
            return {**details, "status": "holding", "reason": decision.reason}

        now = dt_util.utcnow()
        last_change = self._last_command_at
        if trv_state.last_changed > (last_change or trv_state.last_changed):
            last_change = trv_state.last_changed
        minimum_interval = timedelta(minutes=details["minimum_cycle_minutes"])
        wait_remaining = minimum_cycle_remaining(last_change, now, minimum_interval)
        if wait_remaining:
            details["minimum_cycle_wait_remaining_seconds"] = int(
                wait_remaining.total_seconds()
            )
            return {
                **details,
                "status": "waiting for cycle interval",
                "reason": (
                    f"{decision.reason}; waiting {int(wait_remaining.total_seconds())} "
                    "seconds before changing the TRV mode"
                ),
            }

        try:
            await self.hass.services.async_call(
                "climate",
                "set_hvac_mode",
                {ATTR_ENTITY_ID: trv_entity, "hvac_mode": decision.desired_mode},
                blocking=True,
            )
        except HomeAssistantError:
            _LOGGER.exception("Unable to set occupancy-heating TRV %s", trv_entity)
            return {
                **details,
                "status": "control error",
                "reason": f"Unable to set the TRV to {decision.desired_mode}; check Home Assistant logs",
            }

        self._last_command_at = dt_util.utcnow()
        await self._async_save_control_state()
        return {
            **details,
            "status": "changing mode",
            "reason": decision.reason,
            "last_mode_command": self._last_command_at.isoformat(),
        }

    def _unavailable_data(self, details: dict[str, Any], reason: str) -> dict[str, Any]:
        """Publish an explicit status without changing the TRV on invalid inputs."""
        return {**details, "status": "input unavailable", "reason": reason}

    async def _async_load_control_state(self) -> None:
        """Restore cycle and deferred-change state across Home Assistant restarts."""
        stored = await self._store.async_load()
        if isinstance(stored, dict):
            last_command = stored.get("last_command_at")
            if isinstance(last_command, str):
                self._last_command_at = dt_util.parse_datetime(last_command)
                if self._last_command_at is None:
                    _LOGGER.warning("Ignoring invalid stored TRV command timestamp")
            last_heating = stored.get("last_heating_active")
            if isinstance(last_heating, bool):
                self._last_heating_active = last_heating
            waiting = stored.get("waiting_for_heating_change")
            if isinstance(waiting, bool):
                self._waiting_for_heating_change = waiting
            released = stored.get("heating_wait_released")
            if isinstance(released, bool):
                self._heating_wait_released = released
        elif stored is not None:
            _LOGGER.warning("Ignoring invalid stored occupancy-heating state")
        self._state_loaded = True

    async def _async_save_control_state(self) -> None:
        """Persist cycle state so restarts do not cause unnecessary TRV changes."""
        await self._store.async_save(
            {
                "last_command_at": (
                    self._last_command_at.isoformat() if self._last_command_at else None
                ),
                "last_heating_active": self._last_heating_active,
                "waiting_for_heating_change": self._waiting_for_heating_change,
                "heating_wait_released": self._heating_wait_released,
            }
        )
