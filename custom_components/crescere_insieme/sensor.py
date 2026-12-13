"""Entities for today's nursery diary."""

from homeassistant.components.sensor import SensorEntity
from homeassistant.const import UnitOfTime
from homeassistant.util import dt as dt_util

from .entity import ChildEntity, add_child_entities


async def async_setup_entry(hass, entry, async_add_entities):
    """Discover each child in the diary as it is updated."""
    coordinator = entry.runtime_data
    add_child_entities(
        entry,
        async_add_entities,
        lambda child_id: [
            DiarySensor(coordinator, child_id, metric, name)
            for metric, name in (
                ("diary", "Diary"),
                ("bowel_movements", "Bowel movements"),
                ("nap_minutes", "Nap duration"),
            )
        ],
    )


class DiarySensor(ChildEntity, SensorEntity):
    """Expose the selected diary or a live numeric value for today."""

    def __init__(self, coordinator, child_id, metric, name):
        super().__init__(coordinator, child_id, metric, name)
        self._metric = metric
        if metric == "nap_minutes":
            self._attr_native_unit_of_measurement = UnitOfTime.MINUTES

    @property
    def native_value(self):
        if self._metric == "diary":
            return self.coordinator.selected_date(self._child_id).isoformat()
        day = dt_util.now().date().isoformat()
        child = self.coordinator.data.get(self._child_id)
        if child is None or day not in child.days:
            return None
        return child.days[day].get(self._metric)

    @property
    def extra_state_attributes(self):
        if self._metric != "diary" or not self.available:
            return None
        entries = self.coordinator.selected_entries(self._child_id)
        return {
            "child_id": self._child_id,
            "child_name": self.coordinator.data[self._child_id].label,
            "entry_status": "available" if entries is not None else "no_entries",
            "entries": entries,
        }
