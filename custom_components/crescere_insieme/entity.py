"""Shared setup and identity for child entities."""

from hashlib import sha256

from homeassistant.core import callback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import DiaryCoordinator


def add_child_entities(entry, async_add_entities, entities_for_child):
    """Add entities for new children when the account changes."""
    coordinator = entry.runtime_data
    added = set()

    @callback
    def add_children():
        children = coordinator.data.keys() - added
        if not children:
            return
        async_add_entities([
            entity
            for child_id in sorted(children)
            for entity in entities_for_child(child_id)
        ])
        added.update(children)

    entry.async_on_unload(coordinator.async_add_listener(add_children))
    add_children()


class ChildEntity(CoordinatorEntity[DiaryCoordinator]):
    """An entity with a stable child ID and a name from Kindertap."""

    def __init__(self, coordinator, child_id, metric, name):
        super().__init__(coordinator)
        self._child_id = child_id
        self._attr_name = f"{coordinator.data[child_id].label} {name}"
        child_key = sha256(child_id.encode()).hexdigest()
        self._attr_unique_id = f"{child_key}_{metric}"

    @property
    def available(self):
        return super().available and self._child_id in self.coordinator.data
