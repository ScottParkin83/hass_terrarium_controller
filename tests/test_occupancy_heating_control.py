"""Tests for occupancy-heating target mode decisions."""

from datetime import datetime, timedelta, timezone
import importlib.util
from pathlib import Path
import sys
import unittest

CONTROL_PATH = (
    Path(__file__).resolve().parents[1]
    / "custom_components"
    / "occupancy_heating"
    / "control.py"
)
CONTROL_SPEC = importlib.util.spec_from_file_location(
    "occupancy_heating_control_test", CONTROL_PATH
)
assert CONTROL_SPEC is not None and CONTROL_SPEC.loader is not None
CONTROL_MODULE = importlib.util.module_from_spec(CONTROL_SPEC)
sys.modules[CONTROL_SPEC.name] = CONTROL_MODULE
CONTROL_SPEC.loader.exec_module(CONTROL_MODULE)
determine_target_mode = CONTROL_MODULE.determine_target_mode
minimum_cycle_remaining = CONTROL_MODULE.minimum_cycle_remaining


class TargetModeTests(unittest.TestCase):
    def test_requests_heat_only_when_heating_and_occupied(self) -> None:
        decision = determine_target_mode(
            heating_active=True,
            occupied=True,
            current_mode="off",
            heating_changed=False,
            waiting_for_heating_change=False,
            heating_wait_released=False,
        )

        self.assertEqual(decision.desired_mode, "heat")

    def test_defers_unoccupied_trv_until_central_heat_changes(self) -> None:
        deferred = determine_target_mode(
            heating_active=False,
            occupied=False,
            current_mode="heat",
            heating_changed=False,
            waiting_for_heating_change=False,
            heating_wait_released=False,
        )
        self.assertIsNone(deferred.desired_mode)
        self.assertTrue(deferred.waiting_for_heating_change)

        unchanged = determine_target_mode(
            heating_active=False,
            occupied=False,
            current_mode="heat",
            heating_changed=False,
            waiting_for_heating_change=True,
            heating_wait_released=False,
        )
        self.assertIsNone(unchanged.desired_mode)
        self.assertTrue(unchanged.waiting_for_heating_change)

        released = determine_target_mode(
            heating_active=True,
            occupied=False,
            current_mode="heat",
            heating_changed=True,
            waiting_for_heating_change=True,
            heating_wait_released=False,
        )
        self.assertEqual(released.desired_mode, "off")
        self.assertFalse(released.waiting_for_heating_change)
        self.assertTrue(released.heating_wait_released)

    def test_cycle_interval_blocks_early_mode_change(self) -> None:
        now = datetime(2026, 12, 9, 12, tzinfo=timezone.utc)

        remaining = minimum_cycle_remaining(
            now - timedelta(minutes=10),
            now,
            timedelta(minutes=15),
        )

        self.assertEqual(remaining, timedelta(minutes=5))

    def test_cycle_interval_allows_mode_change_after_limit(self) -> None:
        now = datetime(2026, 12, 9, 12, tzinfo=timezone.utc)

        remaining = minimum_cycle_remaining(
            now - timedelta(minutes=16),
            now,
            timedelta(minutes=15),
        )

        self.assertEqual(remaining, timedelta(0))

    def test_wait_release_remains_valid_while_cycle_delay_blocks_off(self) -> None:
        decision = determine_target_mode(
            heating_active=False,
            occupied=False,
            current_mode="heat",
            heating_changed=False,
            waiting_for_heating_change=False,
            heating_wait_released=True,
        )

        self.assertEqual(decision.desired_mode, "off")
        self.assertFalse(decision.waiting_for_heating_change)
        self.assertTrue(decision.heating_wait_released)


if __name__ == "__main__":
    unittest.main()
