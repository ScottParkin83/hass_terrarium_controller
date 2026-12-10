"""Humidity control decisions for the optional mister."""


def should_run_mister(
    humidity: float | None,
    mister_is_on: bool,
    minimum_humidity: float,
    target_humidity: float,
    maximum_humidity: float,
    temperature_safety_cutoff_reached: bool = False,
) -> bool:
    """Apply humidity hysteresis and the maximum-humidity safety cutoff."""
    if (
        temperature_safety_cutoff_reached
        or humidity is None
        or humidity >= maximum_humidity
    ):
        return False
    if mister_is_on:
        return humidity < target_humidity
    return humidity <= minimum_humidity
