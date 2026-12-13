"""Read the normalized diary interchange format."""

from dataclasses import dataclass
from datetime import date
import json
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class ChildDiary:
    """Diary entries for one child under a stable local ID."""

    label: str
    days: dict[str, dict[str, Any]]


def load_diaries(path: Path) -> dict[str, ChildDiary]:
    """Load a snapshot and validate its structure before publishing it."""
    document = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(document, dict) or type(document.get("version")) is not int:
        raise ValueError("Missing diary format version")
    if document["version"] != 1 or not isinstance(document.get("children"), list):
        raise ValueError("Unsupported diary structure")

    children = {}
    for child in document["children"]:
        if not isinstance(child, dict):
            raise ValueError("Invalid child entry")
        child_id = child.get("id")
        label = child.get("label")
        days = child.get("days")
        if (
            not isinstance(child_id, str)
            or not child_id.strip()
            or child_id in children
            or not isinstance(label, str)
            or not label.strip()
            or not isinstance(days, dict)
        ):
            raise ValueError("Invalid child structure or duplicate child ID")
        for day, entries in days.items():
            if date.fromisoformat(day).isoformat() != day or not isinstance(entries, dict):
                raise ValueError("Invalid diary day")
            for key in ("bowel_movements", "nap_minutes"):
                value = entries.get(key)
                if value is not None and (type(value) is not int or value < 0):
                    raise ValueError("Invalid diary count or duration")
        children[child_id] = ChildDiary(label, days)
    return children
