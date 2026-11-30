"""Constants for the beds24 Haussteuerung integration."""

from __future__ import annotations

DOMAIN = "beds24_haussteuerung"
SERVICE_SYNC = "abgleichen"

EVENT_CREATED = "beds24_haussteuerung_booking_created"
EVENT_UPDATED = "beds24_haussteuerung_booking_updated"
EVENT_REMOVED = "beds24_haussteuerung_booking_removed"

LOCAL_UPDATE_SECONDS = 60
ACCESS_RETRY_MINUTES = 5
PAGE_LIMIT = 50

DEFAULT_OPTIONS: dict = {
    "scan_interval_minutes": 15,
    "window_past_days": 1,
    "window_future_months": 18,
    "deletion_threshold": 3,
    "retention_days": 90,
    "default_arrival": "15:00",
    "default_departure": "10:00",
    "info_pin": "PIN",
    "info_arrival": "",
    "info_departure": "",
    "private_notes": "",
    "private_words": [],
    "private_case_sensitive": False,
    "private_info_code": "",
    "include_black": False,
    "zones": [],
    "units": [],
    "doors": [],
    "generators": [],
    "heating": [],
    "dhw": [],
    "presence": [],
    "features": [],
}

LIST_KEYS = (
    "zones",
    "units",
    "doors",
    "generators",
    "heating",
    "dhw",
    "presence",
    "features",
)


def normalize_options(raw: dict | None) -> dict:
    """Fill defaults and copy the editable lists."""

    raw = raw or {}
    merged = {**DEFAULT_OPTIONS, **raw}
    for key in LIST_KEYS:
        merged[key] = [dict(item) for item in list(merged.get(key) or [])]
    source = raw["private_words"] if "private_words" in raw else merged.get("private_notes")
    merged["private_words"] = _private_word_list(source)
    return merged


def _private_word_list(raw: object) -> list[str]:
    """Accept the stored list and the earlier single text field."""

    if isinstance(raw, list):
        parts = [str(item) for item in raw]
    else:
        parts = str(raw or "").replace(",", "\n").splitlines()
    return [part.strip() for part in parts if part.strip()]
