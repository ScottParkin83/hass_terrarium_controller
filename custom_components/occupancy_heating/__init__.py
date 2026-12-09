"""Occupancy-aware TRV control integration."""

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import DOMAIN, PLATFORMS
from .coordinator import OccupancyHeatingCoordinator


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up one room's occupancy-aware heating control."""
    coordinator = OccupancyHeatingCoordinator(hass, entry)
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    await coordinator.async_config_entry_first_refresh()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Apply changes to the room's settings without reloading its sensor."""
    coordinator: OccupancyHeatingCoordinator = hass.data[DOMAIN][entry.entry_id]
    coordinator.settings = {**entry.data, **entry.options}
    await coordinator.async_refresh()


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Stop the coordinator and unload the room's sensor."""
    coordinator: OccupancyHeatingCoordinator = hass.data[DOMAIN][entry.entry_id]
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    await coordinator.async_shutdown()
    if unloaded:
        hass.data[DOMAIN].pop(entry.entry_id)
    return unloaded
