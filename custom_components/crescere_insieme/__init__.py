"""Read-only Home Assistant integration for the Crescere Insieme diary."""

from asyncio import Lock
from datetime import date as Date
from datetime import timedelta
import logging
from pathlib import Path

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_ENTITY_ID, CONF_URL, Platform
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers import entity_registry
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import InvalidAuth, KindertapError
from .config_flow import create_client
from .const import DIARY_FILENAME, DOMAIN
from .diary import ChildDiary, load_diaries
from .panel import async_register_diary_panel, async_remove_diary_panel

PLATFORMS = [Platform.SENSOR, Platform.DATE]
LOGGER = logging.getLogger(__name__)
DIARY_SCHEMA = vol.Schema({vol.Required("child_id"): str, vol.Required("date"): str})


def _service_date(value: str) -> Date:
    try:
        selected = Date.fromisoformat(value)
        if selected.isoformat() != value:
            raise ValueError
        return selected
    except ValueError:
        raise HomeAssistantError("Use a date in YYYY-MM-DD format") from None


class DiaryCoordinator(DataUpdateCoordinator[dict[str, ChildDiary]]):
    """Refresh today’s diary for each child."""

    client = None

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.selected_diaries: dict[str, tuple[Date, dict | None]] = {}
        self._selection_lock = Lock()

    def selected_date(self, child_id: str) -> Date:
        """Return the chosen date, or today while following the live diary."""
        selection = self.selected_diaries.get(child_id)
        return selection[0] if selection is not None else dt_util.now().date()

    def selected_entries(self, child_id: str) -> dict | None:
        """Return the diary shown on the dashboard for this child."""
        selection = self.selected_diaries.get(child_id)
        if selection is not None:
            return selection[1]
        return self.data[child_id].days.get(self.selected_date(child_id).isoformat())

    async def async_read_diary(self, child_id: str, day: Date) -> dict | None:
        """Read a date without changing which diary the dashboard shows."""
        if not self.last_update_success:
            raise HomeAssistantError("The diary is currently unavailable")
        child = self.data.get(child_id)
        if child is None:
            raise HomeAssistantError("Unknown diary child ID")
        day_key = day.isoformat()
        if self.client is None:
            return child.days.get(day_key)
        try:
            return await self.client.diary(child_id, day_key)
        except InvalidAuth:
            if self.config_entry is not None:
                self.config_entry.async_start_reauth(self.hass)
            raise HomeAssistantError("Kindertap sign-in needs attention") from None
        except KindertapError:
            raise HomeAssistantError("Kindertap could not load that diary date") from None

    async def async_select_date(self, child_id: str, day: Date) -> None:
        """Load a chosen date, or resume following today’s automatic updates."""
        async with self._selection_lock:
            today = dt_util.now().date()
            if day > today:
                raise HomeAssistantError("Choose today or an earlier diary date")
            if day == today:
                self.selected_diaries.pop(child_id, None)
            else:
                entries = await self.async_read_diary(child_id, day)
                self.selected_diaries[child_id] = (day, entries)
            self.async_update_listeners()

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
        day = call.data["date"]
        return {
            "date": day,
            "entries": await coordinator.async_read_diary(call.data["child_id"], _service_date(day)),
        }

    async def select_diary_date(call: ServiceCall) -> None:
        child_id = call.data["child_id"]
        if child_id not in coordinator.data:
            raise HomeAssistantError("Unknown diary child ID")
        await coordinator.async_select_date(child_id, _service_date(call.data["date"]))

    hass.services.async_register(
        DOMAIN, "get_diary", get_diary, schema=DIARY_SCHEMA, supports_response=SupportsResponse.ONLY
    )
    hass.services.async_register(
        DOMAIN, "select_diary_date", select_diary_date, schema=DIARY_SCHEMA
    )
    await async_register_diary_panel(hass)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload the sensors and history lookup."""
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    await async_remove_diary_panel(hass)
    hass.services.async_remove(DOMAIN, "get_diary")
    hass.services.async_remove(DOMAIN, "select_diary_date")
    return True


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Purge this entry’s recorded history before Home Assistant removes its entities."""
    if not hass.services.has_service("recorder", "purge_entities"):
        return
    registry = entity_registry.async_get(hass)
    entities = entity_registry.async_entries_for_config_entry(registry, entry.entry_id)
    if entities:
        await hass.services.async_call(
            "recorder",
            "purge_entities",
            {ATTR_ENTITY_ID: [entity.entity_id for entity in entities]},
            blocking=True,
        )
