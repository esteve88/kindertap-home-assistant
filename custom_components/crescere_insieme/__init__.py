"""Read-only Home Assistant integration for the Crescere Insieme diary."""

from datetime import date, timedelta
import logging
from pathlib import Path

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_URL, Platform
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import InvalidAuth, KindertapError
from .config_flow import create_client
from .const import DIARY_FILENAME, DOMAIN
from .diary import ChildDiary, load_diaries

PLATFORMS = [Platform.SENSOR]
LOGGER = logging.getLogger(__name__)


class DiaryCoordinator(DataUpdateCoordinator[dict[str, ChildDiary]]):
    """Refresh today’s diary for each child."""

    client = None

    async def _async_update_data(self) -> dict[str, ChildDiary]:
        if self.client is not None:
            today = dt_util.now().date().isoformat()
            try:
                children = await self.client.children()
                data = {}
                for child_id, label in children.items():
                    diary = await self.client.diary(child_id, today)
                    data[child_id] = ChildDiary(label, {today: diary} if diary is not None else {})
                return data
            except InvalidAuth:
                raise ConfigEntryAuthFailed("Kindertap sign-in needs attention") from None
            except KindertapError:
                raise UpdateFailed("Kindertap diary could not be refreshed") from None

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
        update_interval=timedelta(minutes=5 if CONF_URL in entry.data else 1),
        config_entry=entry,
    )
    if CONF_URL in entry.data:
        coordinator.client, _session = create_client(hass, entry.data)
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
        entries = child.days.get(day)
        if coordinator.client is not None and day != dt_util.now().date().isoformat():
            try:
                entries = await coordinator.client.diary(child_id, day)
            except InvalidAuth:
                entry.async_start_reauth(hass)
                raise HomeAssistantError("Kindertap sign-in needs attention") from None
            except KindertapError:
                raise HomeAssistantError("Kindertap could not load that diary date") from None
        return {"date": day, "entries": entries}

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
