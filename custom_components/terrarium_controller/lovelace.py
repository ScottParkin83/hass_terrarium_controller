"""Serve and register the integration's Lovelace card."""

from __future__ import annotations

import logging

from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)
_DATA_FRONTEND_REGISTERED = f"{DOMAIN}_frontend_registered"
_CARD_BASE_URL = "/terrarium_controller_static/terrarium-condition-history-card.js"


async def async_register_lovelace_resource(hass: HomeAssistant) -> bool:
    """Serve the card files and register the resource when Lovelace uses storage."""
    state = hass.data.setdefault(_DATA_FRONTEND_REGISTERED, {})
    if not state.get("static"):
        await hass.http.async_register_static_paths(
            [
                StaticPathConfig(
                    url_path="/terrarium_controller_static",
                    path=hass.config.path(
                        "custom_components", DOMAIN, "www"
                    ),
                    cache_headers=False,
                )
            ]
        )
        state["static"] = True

    if state.get("resource"):
        return True

    lovelace_data = hass.data.get("lovelace")
    resources = getattr(lovelace_data, "resources", None)
    if resources is None and isinstance(lovelace_data, dict):
        resources = lovelace_data.get("resources")
    if resources is None:
        _LOGGER.debug("Lovelace resources are not available yet")
        return False

    from homeassistant.components.lovelace.resources import (  # noqa: PLC0415
        ResourceStorageCollection,
    )

    if not isinstance(resources, ResourceStorageCollection):
        _LOGGER.info(
            "Lovelace resources use YAML mode; add %s as a module resource",
            _CARD_BASE_URL,
        )
        state["resource"] = True
        return True

    version = (await async_get_integration(hass, DOMAIN)).version
    card_url = f"{_CARD_BASE_URL}?v={version}"
    try:
        await resources.async_get_info()
        existing = [
            resource
            for resource in resources.async_items()
            if str(resource.get("url", "")).startswith(_CARD_BASE_URL)
        ]
        current = [resource for resource in existing if resource["url"] == card_url]
        if current:
            keep = current[0]
        elif existing:
            keep = existing[0]
            await resources.async_update_item(
                keep["id"], {"res_type": "module", "url": card_url}
            )
        else:
            keep = await resources.async_create_item(
                {"res_type": "module", "url": card_url}
            )
        for resource in existing:
            if resource["id"] != keep["id"]:
                await resources.async_delete_item(resource["id"])
    except Exception:
        _LOGGER.warning(
            "Could not register the Terrarium Controller dashboard card. "
            "Add %s as a module resource or restart Home Assistant.",
            card_url,
            exc_info=True,
        )
        return False

    state["resource"] = True
    return True
