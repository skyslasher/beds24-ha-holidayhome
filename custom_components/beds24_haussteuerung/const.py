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

    merged = {**DEFAULT_OPTIONS, **(raw or {})}
    for key in LIST_KEYS:
        merged[key] = [dict(item) for item in list(merged.get(key) or [])]
    return merged
