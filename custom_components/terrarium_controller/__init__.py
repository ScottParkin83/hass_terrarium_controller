"""Automatic terrarium temperature and humidity controller."""

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .const import CONF_ENABLED, CONF_NIGHT_MODE_ENABLED, DOMAIN
from .coordinator import TerrariumCoordinator

PLATFORMS = [Platform.SENSOR, Platform.SWITCH]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up the controller from a UI-created config entry."""
    coordinator = TerrariumCoordinator(hass, entry)
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    await coordinator.async_config_entry_first_refresh()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Apply options and pause/resume changes without reloading entities."""
    coordinator: TerrariumCoordinator = hass.data[DOMAIN][entry.entry_id]
    new_settings = {**entry.data, **entry.options}
    changed = new_settings != coordinator.settings
    coordinator.settings = new_settings
    coordinator.enabled = new_settings.get(CONF_ENABLED, True)
    coordinator.night_mode_enabled = new_settings.get(CONF_NIGHT_MODE_ENABLED, True)
    if changed:
        await coordinator.async_refresh()


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload platforms and stop controlling equipment."""
    coordinator: TerrariumCoordinator = hass.data[DOMAIN][entry.entry_id]
    await coordinator.async_prepare_unload()
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        hass.data[DOMAIN].pop(entry.entry_id)
    return unloaded
