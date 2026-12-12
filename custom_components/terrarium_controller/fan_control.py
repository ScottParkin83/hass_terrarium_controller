"""Fan activation rules."""


def should_run_fan(
    temperature: float,
    minimum_temperature: float,
    overheating: bool,
    cooling_requested: bool,
    humidity_ventilation_requested: bool,
    night_mode_active: bool,
) -> bool:
    """Run the fan for safety or demand, subject to the minimum temperature."""
    if overheating:
        return True
    if temperature < minimum_temperature:
        return False
    return (
        cooling_requested or humidity_ventilation_requested
    ) and not night_mode_active
