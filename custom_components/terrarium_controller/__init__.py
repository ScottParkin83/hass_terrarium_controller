"""Automatic terrarium temperature and humidity controller."""

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.start import async_at_started

from .const import (
    CONF_ENABLED,
    CONF_NIGHT_MODE_ENABLED,
    CONF_TARGET_HUMIDITY,
    CONF_TARGET_TEMPERATURE,
    DOMAIN,
)
from .coordinator import TerrariumCoordinator
from .lovelace import async_register_lovelace_resource

PLATFORMS = [Platform.NUMBER, Platform.SENSOR, Platform.SWITCH]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up the controller from a UI-created config entry."""
    coordinator = TerrariumCoordinator(hass, entry)
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    await coordinator.async_config_entry_first_refresh()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entity_registry = er.async_get(hass)
    coordinator.number_entity_ids = {
        "temperature_target_entity": entity_registry.async_get_entity_id(
            "number", DOMAIN, f"{entry.entry_id}_{CONF_TARGET_TEMPERATURE}"
        ),
        "humidity_target_entity": entity_registry.async_get_entity_id(
            "number", DOMAIN, f"{entry.entry_id}_{CONF_TARGET_HUMIDITY}"
        ),
    }
    await coordinator.async_refresh()
    if not await async_register_lovelace_resource(hass):
        async def _retry_lovelace_registration(_hass: HomeAssistant) -> None:
            await async_register_lovelace_resource(_hass)

        entry.async_on_unload(async_at_started(hass, _retry_lovelace_registration))
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Apply options and pause/resume changes without reloading entities."""
    coordinator: TerrariumCoordinator = hass.data[DOMAIN][entry.entry_id]
    new_settings = {**entry.data, **entry.options}
    changed = new_settings != coordinator.settings
    coordinator.set_settings(new_settings)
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
