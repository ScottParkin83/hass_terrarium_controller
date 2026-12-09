"""Pure occupancy/heating decisions for room TRVs."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta


@dataclass(frozen=True)
class TargetDecision:
    """Desired mode and state for the heating-change wait rule."""

    desired_mode: str | None
    waiting_for_heating_change: bool
    heating_wait_released: bool
    reason: str


def determine_target_mode(
    *,
    heating_active: bool,
    occupied: bool,
    current_mode: str,
    heating_changed: bool,
    waiting_for_heating_change: bool,
    heating_wait_released: bool,
) -> TargetDecision:
    """Choose heat/off while deferring an unoccupied TRV change as requested."""
    waiting = waiting_for_heating_change
    released = heating_wait_released

    if waiting and current_mode != "heat":
        waiting = False
        released = False
    elif waiting and not heating_changed:
        return TargetDecision(
            None,
            True,
            released,
            "The TRV is left in heat mode until central heating changes state",
        )
    elif waiting:
        waiting = False
        released = True

    if current_mode != "heat":
        released = False

    should_defer = current_mode == "heat" and not heating_active and not occupied
    if should_defer and not released:
        return TargetDecision(
            None,
            True,
            False,
            "The room is unoccupied while central heating is inactive; waiting for a heating-state change",
        )

    if heating_active and occupied:
        return TargetDecision(
            "heat",
            False,
            released,
            "Central heating is active and the room is occupied",
        )
    if not heating_active:
        return TargetDecision(
            "off",
            False,
            released,
            "Central heating is not actively heating",
        )
    return TargetDecision("off", False, released, "The room is unoccupied")


def minimum_cycle_remaining(
    last_change: datetime | None,
    now: datetime,
    minimum_interval: timedelta,
) -> timedelta:
    """Return how long remains before the next TRV mode change is permitted."""
    if last_change is None:
        return timedelta(0)
    return max(minimum_interval - (now - last_change), timedelta(0))
