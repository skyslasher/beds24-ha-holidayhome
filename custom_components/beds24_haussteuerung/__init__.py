"""beds24 Haussteuerung: bookings, phases, presence, and UniFi visitors."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .beds24 import Beds24Client
from .const import DOMAIN, SERVICE_SYNC
from .coordinator import HausCoordinator
from .store import LocalStore
from .unifi import UnifiClient

PLATFORMS = [Platform.CALENDAR, Platform.SENSOR, Platform.BINARY_SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    store = LocalStore(hass, entry.entry_id)
    await store.async_load()
    data = entry.data
    coordinator = HausCoordinator(
        hass,
        entry,
        store,
        Beds24Client(async_get_clientsession(hass), data["beds24_token"]),
        UnifiClient(
            async_get_clientsession(hass, verify_ssl=bool(data.get("unifi_verify_ssl"))),
            data["unifi_host"],
            data["unifi_token"],
        ),
    )
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    await coordinator.async_config_entry_first_refresh()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    if not hass.services.has_service(DOMAIN, SERVICE_SYNC):

        async def _handle_sync(_call) -> None:
            coordinators = list(hass.data.get(DOMAIN, {}).values())
            for item in coordinators:
                await item.async_request_sync()

        hass.services.async_register(DOMAIN, SERVICE_SYNC, _handle_sync)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        hass.data[DOMAIN].pop(entry.entry_id, None)
        if not hass.data[DOMAIN] and hass.services.has_service(DOMAIN, SERVICE_SYNC):
            hass.services.async_remove(DOMAIN, SERVICE_SYNC)
    return unloaded


async def _async_reload(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)
