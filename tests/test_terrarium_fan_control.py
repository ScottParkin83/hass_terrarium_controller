"""Tests for minimum-temperature fan activation."""

import importlib.util
from pathlib import Path
import sys
import unittest

CONTROL_PATH = (
    Path(__file__).resolve().parents[1]
    / "custom_components"
    / "terrarium_controller"
    / "fan_control.py"
)
CONTROL_SPEC = importlib.util.spec_from_file_location(
    "terrarium_fan_control_test", CONTROL_PATH
)
assert CONTROL_SPEC is not None and CONTROL_SPEC.loader is not None
CONTROL_MODULE = importlib.util.module_from_spec(CONTROL_SPEC)
sys.modules[CONTROL_SPEC.name] = CONTROL_MODULE
CONTROL_SPEC.loader.exec_module(CONTROL_MODULE)
should_run_fan = CONTROL_MODULE.should_run_fan


class FanControlTests(unittest.TestCase):
    def test_minimum_temperature_blocks_cooling_and_humidity_ventilation(self) -> None:
        self.assertFalse(should_run_fan(17.5, 18, False, True, False, False))
        self.assertFalse(should_run_fan(17.5, 18, False, False, True, False))

    def test_fan_can_run_at_minimum_temperature_for_humidity(self) -> None:
        self.assertTrue(should_run_fan(18, 18, False, False, True, False))

    def test_minimum_temperature_does_not_disable_safety_ventilation(self) -> None:
        self.assertTrue(should_run_fan(30, 18, True, False, False, True))

    def test_night_mode_still_suppresses_non_safety_ventilation(self) -> None:
        self.assertFalse(should_run_fan(22, 18, False, True, True, True))


if __name__ == "__main__":
    unittest.main()
