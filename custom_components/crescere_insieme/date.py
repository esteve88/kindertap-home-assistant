"""Date controls for browsing a child’s diary."""

from datetime import date

from homeassistant.components.date import DateEntity

from .entity import ChildEntity, add_child_entities


async def async_setup_entry(hass, entry, async_add_entities):
    """Expose a diary date control for each child."""
    add_child_entities(
        entry,
        async_add_entities,
        lambda child_id: [DiaryDate(entry.runtime_data, child_id, "diary_date", "Diary date")],
    )


class DiaryDate(ChildEntity, DateEntity):
    """Select the date shown by the matching diary sensor."""

    @property
    def native_value(self) -> date:
        return self.coordinator.selected_date(self._child_id)

    async def async_set_value(self, value: date) -> None:
        await self.coordinator.async_select_date(self._child_id, value)
