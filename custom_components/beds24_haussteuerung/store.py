"""Local booking store. The PIN is kept here and is not written to the log."""

from __future__ import annotations

from homeassistant.helpers.storage import Store

from .const import DOMAIN
from .logic import Booking, Tombstone, booking_from_dict, booking_to_dict


class LocalStore:
    """Persistent copy of the last complete booking state."""

    def __init__(self, hass, entry_id: str) -> None:
        self._store: Store[dict] = Store(hass, 1, f"{DOMAIN}.{entry_id}")
        self.bookings: dict[str, Booking] = {}
        self.tombstones: list[Tombstone] = []
        self.units: dict[str, dict] = {}
        self.notified = {"pin": [], "pin_rejected": [], "doors": [], "conflict": [], "stale": []}
        self.mapping_hash: str | None = None

    async def async_load(self) -> None:
        data = await self._store.async_load() or {}
        self.bookings = {
            str(key): booking_from_dict(value)
            for key, value in (data.get("bookings") or {}).items()
            if isinstance(value, dict)
        }
        self.tombstones = [
            Tombstone(
                booking_id=str(item["booking_id"]),
                visitor_id=str(item["visitor_id"]),
                unit_id=str(item.get("unit_id") or ""),
            )
            for item in data.get("tombstones") or []
            if item.get("booking_id") and item.get("visitor_id")
        ]
        self.units = {
            str(key): {"last_success": value.get("last_success"), "stale": bool(value.get("stale"))}
            for key, value in (data.get("units") or {}).items()
            if isinstance(value, dict)
        }
        notified = data.get("notified") or {}
        self.notified = {
            "pin": [str(item) for item in notified.get("pin") or []],
            "pin_rejected": [str(item) for item in notified.get("pin_rejected") or []],
            "doors": [str(item) for item in notified.get("doors") or []],
            "conflict": [str(item) for item in notified.get("conflict") or []],
            "stale": [str(item) for item in notified.get("stale") or []],
        }
        self.mapping_hash = data.get("mapping_hash")

    async def async_save(self) -> None:
        await self._store.async_save(
            {
                "bookings": {key: booking_to_dict(booking) for key, booking in self.bookings.items()},
                "tombstones": [
                    {
                        "booking_id": tomb.booking_id,
                        "visitor_id": tomb.visitor_id,
                        "unit_id": tomb.unit_id,
                    }
                    for tomb in self.tombstones
                ],
                "units": self.units,
                "notified": self.notified,
                "mapping_hash": self.mapping_hash,
            }
        )
