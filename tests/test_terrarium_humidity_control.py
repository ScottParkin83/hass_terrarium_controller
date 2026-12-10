"""Tests for optional mister humidity hysteresis."""

import importlib.util
from pathlib import Path
import sys
import unittest

CONTROL_PATH = (
    Path(__file__).resolve().parents[1]
    / "custom_components"
    / "terrarium_controller"
    / "humidity_control.py"
)
CONTROL_SPEC = importlib.util.spec_from_file_location(
    "terrarium_humidity_control_test", CONTROL_PATH
)
assert CONTROL_SPEC is not None and CONTROL_SPEC.loader is not None
CONTROL_MODULE = importlib.util.module_from_spec(CONTROL_SPEC)
sys.modules[CONTROL_SPEC.name] = CONTROL_MODULE
CONTROL_SPEC.loader.exec_module(CONTROL_MODULE)
should_run_mister = CONTROL_MODULE.should_run_mister


class MisterControlTests(unittest.TestCase):
    def test_starts_at_minimum_humidity(self) -> None:
        self.assertTrue(should_run_mister(40, False, 40, 50, 75))

    def test_stops_at_target_humidity(self) -> None:
        self.assertFalse(should_run_mister(50, True, 40, 50, 75))

    def test_remains_on_between_minimum_and_target(self) -> None:
        self.assertTrue(should_run_mister(45, True, 40, 50, 75))
        self.assertFalse(should_run_mister(45, False, 40, 50, 75))

    def test_maximum_humidity_overrides_existing_on_state(self) -> None:
        self.assertFalse(should_run_mister(75, True, 40, 50, 75))

    def test_temperature_safety_cutoff_overrides_humidity_request(self) -> None:
        self.assertFalse(
            should_run_mister(
                35,
                False,
                40,
                50,
                75,
                temperature_safety_cutoff_reached=True,
            )
        )

    def test_missing_humidity_turns_mister_off(self) -> None:
        self.assertFalse(should_run_mister(None, True, 40, 50, 75))


if __name__ == "__main__":
    unittest.main()
