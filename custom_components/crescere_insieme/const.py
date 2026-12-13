"""Constants for the Crescere Insieme diary integration."""

from hashlib import sha256

DOMAIN = "crescere_insieme"
DIARY_FILENAME = "crescere_insieme_diary.json"


def child_unique_id(child_id: str, metric: str) -> str:
    """Identify child entities without relying on their display names."""
    child_key = sha256(child_id.encode()).hexdigest()
    return f"{child_key}_{metric}"
