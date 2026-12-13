"""Read-only Home Assistant integration for the Crescere Insieme diary."""

from datetime import date, timedelta
import logging
from pathlib import Path

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import DIARY_FILENAME, DOMAIN
from .diary import ChildDiary, load_diaries

PLATFORMS = [Platform.SENSOR]
LOGGER = logging.getLogger(__name__)


class DiaryCoordinator(DataUpdateCoordinator[dict[str, ChildDiary]]):
    """Refresh the local diary outside the event loop."""

    async def _async_update_data(self) -> dict[str, ChildDiary]:
        path = Path(self.hass.config.path(DIARY_FILENAME))
        try:
            return await self.hass.async_add_executor_job(load_diaries, path)
        except (OSError, ValueError):
            raise UpdateFailed("The local diary file is unreadable or invalid") from None


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Load the snapshot and register sensors and history lookup."""
    coordinator = DiaryCoordinator(
        hass,
        LOGGER,
        name=DOMAIN,
        update_interval=timedelta(minutes=1),
        config_entry=entry,
    )
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    async def get_diary(call: ServiceCall) -> dict:
        if not coordinator.last_update_success:
            raise HomeAssistantError("The diary is currently unavailable")
        child_id = call.data["child_id"]
        day = call.data["date"]
        child = coordinator.data.get(child_id)
        if child is None:
            raise HomeAssistantError("Unknown diary child ID")
        try:
            if date.fromisoformat(day).isoformat() != day:
                raise ValueError
        except ValueError:
            raise HomeAssistantError("Use a date in YYYY-MM-DD format") from None
        return {"date": day, "entries": child.days.get(day)}

    hass.services.async_register(
        DOMAIN,
        "get_diary",
        get_diary,
        schema=vol.Schema({vol.Required("child_id"): str, vol.Required("date"): str}),
        supports_response=SupportsResponse.ONLY,
    )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload the sensors and history lookup."""
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    hass.services.async_remove(DOMAIN, "get_diary")
    return True
