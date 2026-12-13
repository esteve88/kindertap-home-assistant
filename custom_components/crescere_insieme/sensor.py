"""Entities for today's nursery diary."""

from hashlib import sha256

from homeassistant.components.sensor import SensorEntity
from homeassistant.const import UnitOfTime
from homeassistant.core import callback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from . import DiaryCoordinator


async def async_setup_entry(hass, entry, async_add_entities):
    """Discover each child in the diary as it is updated."""
    coordinator = entry.runtime_data
    added = set()

    @callback
    def add_children():
        children = coordinator.data.keys() - added
        if not children:
            return
        async_add_entities(
            DiarySensor(coordinator, child_id, metric, name)
            for child_id in sorted(children)
            for metric, name in (
                ("diary", "Diary"),
                ("bowel_movements", "Bowel movements"),
                ("nap_minutes", "Nap duration"),
            )
        )
        added.update(children)

    entry.async_on_unload(coordinator.async_add_listener(add_children))
    add_children()


class DiarySensor(CoordinatorEntity[DiaryCoordinator], SensorEntity):
    """Expose today's date and diary fields or a numeric diary value."""

    def __init__(self, coordinator, child_id, metric, name):
        super().__init__(coordinator)
        self._child_id = child_id
        self._metric = metric
        self._attr_name = f"{coordinator.data[child_id].label} {name}"
        child_key = sha256(child_id.encode()).hexdigest()
        self._attr_unique_id = f"{child_key}_{metric}"
        if metric == "nap_minutes":
            self._attr_native_unit_of_measurement = UnitOfTime.MINUTES

    @property
    def available(self):
        return super().available and self._child_id in self.coordinator.data

    @property
    def native_value(self):
        day = dt_util.now().date().isoformat()
        child = self.coordinator.data.get(self._child_id)
        if child is None or day not in child.days:
            return None
        if self._metric == "diary":
            return day
        return child.days[day].get(self._metric)

    @property
    def extra_state_attributes(self):
        if self._metric != "diary" or not self.available:
            return None
        day = dt_util.now().date().isoformat()
        entries = self.coordinator.data[self._child_id].days.get(day)
        return {"entries": entries} if entries is not None else None
