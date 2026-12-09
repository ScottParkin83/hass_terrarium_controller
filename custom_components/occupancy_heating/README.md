# Occupancy Heating

Home Assistant custom integration that controls a room's TRV from its occupancy sensor and the central climate entity's `hvac_action`.

## Setup

Add **Occupancy Heating** once for each room. For each entry, select:

- a room occupancy `binary_sensor`;
- the central heating `climate` entity that reports `hvac_action: heating` while it is actively heating;
- the room TRV `climate` entity; and
- the minimum time between TRV `heat`/`off` mode changes, in minutes (default: 15; configurable from 1 to 240).

The integration sets a TRV to `heat` only when central heating is active and the room is occupied. Otherwise, it requests `off`, subject to the battery-saving rules below.

## Battery-saving behavior

- It only calls the climate service when the TRV's reported HVAC mode differs from the requested mode.
- At least the configured interval must pass between TRV mode changes. The interval is measured from the last successful command or the TRV's last state change, whichever is later, and is preserved across Home Assistant restarts.
- If a TRV is already in `heat` mode while central heating is inactive and the room is unoccupied, it is left unchanged until the central climate entity's `hvac_action` changes. The integration then reevaluates the latest occupancy and heating state.
- The deferred decision and recent command time are stored across restarts.
- If the occupancy sensor, central `hvac_action`, or TRV state is unavailable, the integration does not make a mode change and reports the reason in the room's **Heating control status** sensor.

Each room has a separate **Heating control status** sensor showing the current decision, reported/requested TRV modes, occupancy, central heating action, and any remaining cycle delay.
