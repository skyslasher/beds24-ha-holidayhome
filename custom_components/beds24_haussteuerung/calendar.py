"""One calendar per bookable unit."""

from __future__ import annotations

from datetime import datetime

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .entity import device_info


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(UnitCalendar(coordinator, unit) for unit in coordinator.options["units"])


class UnitCalendar(CoordinatorEntity, CalendarEntity):
    """Bookings of one unit. Conflict stays visible and is named as such."""

    _attr_has_entity_name = True

    def __init__(self, coordinator, unit: dict) -> None:
        super().__init__(coordinator)
        self._unit_id = unit["id"]
        self._attr_unique_id = f"{coordinator.entry.entry_id}_calendar_{unit['id']}"
        self._attr_name = unit.get("name") or unit["id"]
        self._attr_device_info = device_info(coordinator.entry.entry_id)

    @property
    def event(self) -> CalendarEvent | None:
        now = dt_util.now()
        upcoming = [item for item in self._events() if item.end > now]
        upcoming.sort(key=lambda item: item.start)
        return upcoming[0] if upcoming else None

    async def async_get_events(
        self,
        hass: HomeAssistant,
        start_date: datetime,
        end_date: datetime,
    ) -> list[CalendarEvent]:
        return [item for item in self._events() if item.end > start_date and item.start < end_date]

    def _events(self) -> list[CalendarEvent]:
        rows = (self.coordinator.data or {}).get("units", {}).get(self._unit_id, {}).get("bookings", [])
        events = []
        for row in rows:
            summary = row.get("guest_name") or f"Buchung {row['booking_id']}"
            if row.get("conflict"):
                summary += ", Konflikt"
            lines = [f"Buchung {row['booking_id']}"]
            if row.get("private"):
                lines.append("Privat")
            language = str(row.get("guest_language") or "").strip()
            if language:
                lines.append(f"Sprache: {language}")
            for name, value in (row.get("features") or {}).items():
                lines.append(f"{name}: {value}")
            lines.extend(self._info_lines(row["booking_id"]))
            events.append(
                CalendarEvent(
                    summary=summary,
                    start=datetime.fromisoformat(row["window_start"]),
                    end=datetime.fromisoformat(row["window_end"]),
                    description="\n".join(lines),
                )
            )
        return events

    def _info_lines(self, booking_id: str) -> list[str]:
        booking = self.coordinator.store.bookings.get(str(booking_id))
        if booking is None:
            return []
        return [f"{code}: {text}" if text else code for code, text in booking.info_items]
