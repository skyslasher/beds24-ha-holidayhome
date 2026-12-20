"""Pure booking, phase, and access rules for the integration."""

from __future__ import annotations

import calendar
import hashlib
import json
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timedelta, tzinfo

COMFORT = "Komfort"
PREHEAT = "Vorheizen"
SETBACK = "Absenken"
FROST = "Frost"
PHASES = (COMFORT, PREHEAT, SETBACK, FROST)

CURRENT = "aktuell"
STALE = "veraltet"
UNKNOWN = "unbekannt"
PENDING = "ausstehend"

CONFIRMED_STATES = {"confirmed", "new"}
IGNORED_STATES = {"request", "inquiry", "black", "inquiryinvoice"}


class PageError(Exception):
    """The beds24 page cannot be compared."""


class NormalizeError(Exception):
    """One booking cannot be turned into the internal shape."""


@dataclass(frozen=True)
class FeatureSpec:
    """A configured note or info-code marker."""

    name: str
    notes_text: str = ""
    info_code: str = ""


@dataclass(frozen=True)
class NormalizeSettings:
    """Clock, codes, and markers used while reading a booking."""

    zone: tzinfo
    pin_code: str
    arrival_code: str
    departure_code: str
    default_arrival: time
    default_departure: time
    private_code: str
    private_words: tuple[str, ...] = ()
    private_case_sensitive: bool = False
    include_black: bool = False
    features: tuple[FeatureSpec, ...] = ()


@dataclass(frozen=True)
class Booking:
    """Stored booking. The PIN stays here and must not be logged or fired."""

    id: str
    unit_id: str
    room_id: str
    window_start: datetime
    window_end: datetime
    pin: str = ""
    guest_name: str = ""
    guest_language: str = ""
    private: bool = False
    features: dict[str, str] = field(default_factory=dict)
    info_items: tuple[tuple[str, str], ...] = ()
    visitor_id: str | None = None
    access_pending: bool = False
    applied: bool = True
    conflict: bool = False


@dataclass(frozen=True)
class FetchItem:
    """One row from a unit fetch, after it has been normalized."""

    id: str
    status: str
    booking: Booking | None = None


@dataclass(frozen=True)
class UnitFetch:
    """Outcome of one unit's read. A failed read carries no rows."""

    unit_id: str
    ok: bool
    items: tuple[FetchItem, ...] = ()


@dataclass(frozen=True)
class Tombstone:
    """Visitor that still has to be removed after its booking left storage."""

    booking_id: str
    visitor_id: str
    unit_id: str


@dataclass(frozen=True)
class ReconcileResult:
    """Storage and events produced by one comparison."""

    bookings: dict[str, Booking]
    tombstones: tuple[Tombstone, ...]
    events: tuple[dict, ...]
    succeeded: frozenset[str]
    failed: frozenset[str]


@dataclass(frozen=True)
class AccessAction:
    """One visitor write. Unchanged bookings produce no action."""

    kind: str
    booking_id: str
    visitor_id: str | None = None


def add_months(day: date, months: int) -> date:
    """Return the same day of month, clipped to the target month."""

    index = day.month - 1 + months
    year = day.year + index // 12
    month = index % 12 + 1
    last = calendar.monthrange(year, month)[1]
    return date(year, month, min(day.day, last))


def parse_clock(value: object) -> time | None:
    """Parse HH:MM or HH:MM:SS. Empty and unreadable values return None."""

    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    parts = text.split(":")
    if len(parts) not in (2, 3):
        return None
    try:
        hour = int(parts[0])
        minute = int(parts[1])
        second = int(parts[2]) if len(parts) == 3 else 0
    except ValueError:
        return None
    if not (0 <= hour <= 23 and 0 <= minute <= 59 and 0 <= second <= 59):
        return None
    return time(hour, minute, second)


def parse_booking_page(payload: object) -> tuple[list[dict], bool]:
    """Return the rows of one beds24 page and whether another page exists."""

    if not isinstance(payload, dict) or payload.get("success") is False:
        raise PageError("shape")
    data = payload.get("data")
    if not isinstance(data, list):
        raise PageError("shape")
    for item in data:
        if not isinstance(item, dict) or item.get("id") in (None, ""):
            raise PageError("id")
    pages = payload.get("pages") or {}
    if not isinstance(pages, dict):
        raise PageError("shape")
    more = bool(pages.get("nextPageExists") or pages.get("nextPageLink"))
    return data, more


def rooms_from_properties(payload: object) -> list[dict]:
    """Return bookable rooms from one GET /properties page."""

    data, _more = parse_booking_page(payload)
    rooms: list[dict] = []
    for prop in data:
        property_name = str(prop.get("name") or "").strip()
        room_types = prop.get("roomTypes") or []
        if not isinstance(room_types, list):
            raise PageError("rooms")
        for room in room_types:
            if not isinstance(room, dict) or room.get("id") in (None, ""):
                continue
            name = str(room.get("name") or "").strip() or str(room["id"])
            rooms.append({"id": str(room["id"]), "name": name, "property": property_name})
    return rooms


def info_pairs(items: object) -> tuple[tuple[str, str], ...]:
    """Every info code and its text, in the order beds24 returned them."""

    if not isinstance(items, list):
        return ()
    pairs: list[tuple[str, str]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        code = str(item.get("code") or "").strip()
        if not code:
            continue
        text = item.get("text")
        pairs.append((code, "" if text is None else str(text).strip()))
    return tuple(pairs)


def _stored_info_items(raw: object) -> tuple[tuple[str, str], ...]:
    if not isinstance(raw, list):
        return ()
    return tuple(
        (str(item.get("code") or "").strip(), str(item.get("text") or ""))
        for item in raw
        if isinstance(item, dict) and str(item.get("code") or "").strip()
    )


def info_text(items: object, code: str) -> str | None:
    """Return the text of an info item. Matching ignores the code's case."""

    if not code or not isinstance(items, list):
        return None
    wanted = code.casefold()
    for item in items:
        if not isinstance(item, dict):
            continue
        if str(item.get("code", "")).strip().casefold() != wanted:
            continue
        text = item.get("text")
        if text is None:
            return None
        return str(text).strip()
    return None


def content_checksum(booking: Booking) -> str:
    """Checksum of the fields that decide whether a booking changed."""

    payload = {
        "unit_id": booking.unit_id,
        "room_id": booking.room_id,
        "window_start": booking.window_start.isoformat(),
        "window_end": booking.window_end.isoformat(),
        "pin": booking.pin,
        "guest_name": booking.guest_name,
        "private": booking.private,
        "features": booking.features,
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def public_fields(booking: Booking) -> dict:
    """Fields safe to put on an event, a state, or into a log."""

    return {
        "booking_id": booking.id,
        "unit_id": booking.unit_id,
        "room_id": booking.room_id,
        "window_start": booking.window_start.isoformat(),
        "window_end": booking.window_end.isoformat(),
        "counts": counts(booking),
        "has_pin": bool(booking.pin),
        "guest_name": booking.guest_name,
        "guest_language": booking.guest_language,
        "private": booking.private,
        "features": dict(booking.features),
        "conflict": booking.conflict,
    }


def booking_to_dict(booking: Booking) -> dict:
    """Serialize a booking, including the PIN, for the local store."""

    data = public_fields(booking)
    data.update(
        {
            "pin": booking.pin,
            "info_items": [{"code": code, "text": text} for code, text in booking.info_items],
            "visitor_id": booking.visitor_id,
            "access_pending": booking.access_pending,
            "applied": booking.applied,
        }
    )
    return data


def booking_from_dict(data: dict) -> Booking:
    """Restore a booking from the local store."""

    return Booking(
        id=str(data["booking_id"]),
        unit_id=str(data["unit_id"]),
        room_id=str(data["room_id"]),
        window_start=datetime.fromisoformat(data["window_start"]),
        window_end=datetime.fromisoformat(data["window_end"]),
        pin=str(data.get("pin") or ""),
        guest_name=str(data.get("guest_name") or ""),
        guest_language=str(data.get("guest_language") or ""),
        private=bool(data.get("private")),
        features={str(key): str(value) for key, value in (data.get("features") or {}).items()},
        info_items=_stored_info_items(data.get("info_items")),
        visitor_id=data.get("visitor_id") or None,
        access_pending=bool(data.get("access_pending")),
        applied=bool(data.get("applied", True)),
        conflict=bool(data.get("conflict")),
    )


def _guest_language(value: object) -> str:
    """beds24 stores GUESTLANGUAGE as the booking field lang, a two-letter code."""

    if not isinstance(value, str):
        return ""
    return value.strip().lower()


def guest_name_from(raw: dict) -> str:
    """Guest name from the booking, then from the first listed additional guest."""

    name = _join_name(raw.get("firstName"), raw.get("lastName"))
    if name:
        return name
    guests = raw.get("bookingGuests")
    rows = guests.get("guests") if isinstance(guests, dict) else guests
    if not isinstance(rows, list):
        return ""
    for row in rows:
        if not isinstance(row, dict):
            continue
        name = _join_name(row.get("firstName"), row.get("lastName"))
        if name:
            return name
    return ""


def visitor_name_parts(guest_name: str, booking_id: str) -> tuple[str, str]:
    """UniFi requires both names. A missing surname keeps the booking number."""

    parts = guest_name.split()
    if not parts:
        return "Buchung", booking_id
    if len(parts) == 1:
        return parts[0], booking_id
    return parts[0], " ".join(parts[1:])


def _join_name(first: object, last: object) -> str:
    return " ".join(part for part in (str(first or "").strip(), str(last or "").strip()) if part)


def counts(booking: Booking) -> bool:
    """True when the booking drives phases, presence, and heating."""

    return booking.applied and not booking.conflict


def visitor_missing(code: object) -> bool:
    """True when Access reports that the stored visitor was removed."""

    return str(code or "").strip().casefold() in {
        "code_resource_not_found",
        "code_user_worker_not_exists",
    }


def visitor_desired(booking: Booking) -> bool:
    """True when this booking should have a visitor on the controller."""

    return counts(booking) and bool(booking.pin)


def normalize_booking(
    raw: dict,
    unit_id: str,
    room_id: str,
    settings: NormalizeSettings,
) -> FetchItem | None:
    """Turn one API object into a fetch item, or ignore another room."""

    if not isinstance(raw, dict):
        raise NormalizeError("shape")
    if raw.get("id") in (None, ""):
        raise NormalizeError("id")
    if raw.get("roomId") in (None, ""):
        raise NormalizeError("room")
    if str(raw["roomId"]) != str(room_id):
        return None
    status = str(raw.get("status") or "").strip().lower()
    booking_id = str(raw["id"])
    if status == "cancelled":
        return FetchItem(booking_id, "cancelled")
    counted = set(CONFIRMED_STATES)
    if settings.include_black:
        counted.add("black")
    if status in IGNORED_STATES and status not in counted:
        return None
    if status not in counted:
        raise NormalizeError("status")
    items = raw.get("infoItems", [])
    if items is None:
        items = []
    if not isinstance(items, list):
        raise NormalizeError("info")
    notes = raw.get("notes")
    if notes is None:
        notes = ""
    elif not isinstance(notes, str):
        raise NormalizeError("notes")
    try:
        arrival = date.fromisoformat(str(raw.get("arrival") or "")[:10])
        departure = date.fromisoformat(str(raw.get("departure") or "")[:10])
    except ValueError as err:
        raise NormalizeError("date") from err
    start_clock = _clock_from(items, settings.arrival_code) or parse_clock(raw.get("arrivalTime"))
    if start_clock is None:
        start_clock = settings.default_arrival
    end_clock = _clock_from(items, settings.departure_code) or settings.default_departure
    start = datetime.combine(arrival, start_clock, tzinfo=settings.zone)
    end = datetime.combine(departure, end_clock, tzinfo=settings.zone)
    if end <= start:
        raise NormalizeError("window")
    pin = info_text(items, settings.pin_code) if settings.pin_code else None
    booking = Booking(
        id=booking_id,
        unit_id=unit_id,
        room_id=str(room_id),
        window_start=start,
        window_end=end,
        pin=pin or "",
        guest_name=guest_name_from(raw),
        guest_language=_guest_language(raw.get("lang")),
        info_items=info_pairs(items),
        private=_is_private(notes, items, settings),
        features=_features(notes, items, settings),
    )
    return FetchItem(booking_id, "confirmed", booking)


def reconcile(
    stored: dict[str, Booking],
    fetches: list[UnitFetch],
    tombstones: list[Tombstone],
    *,
    window_start: date,
    window_end: date,
    threshold: int,
    units: list[dict] | None = None,
) -> ReconcileResult:
    """Compare one complete read per unit with the stored bookings.

    A unit whose read failed, or whose unexplained absences exceed the
    threshold, is left untouched. Absence is not a deletion while another
    unit could not be read, because the booking may have moved there.
    An explicit cancelled row is applied as soon as its own unit was read.
    """

    transport_failed = {fetch.unit_id for fetch in fetches if not fetch.ok}
    readable = [fetch for fetch in fetches if fetch.ok]
    seen: set[str] = set()
    for fetch in readable:
        for item in fetch.items:
            seen.add(item.id)

    suspicious: dict[str, list[Booking]] = {}
    threshold_failed: set[str] = set()
    for fetch in readable:
        missing = [
            booking
            for booking in stored.values()
            if booking.unit_id == fetch.unit_id
            and _in_window(booking, window_start, window_end)
            and booking.id not in {item.id for item in fetch.items}
            and booking.id not in seen
        ]
        suspicious[fetch.unit_id] = missing
        if len(missing) > threshold:
            threshold_failed.add(fetch.unit_id)

    current = dict(stored)
    kept_tombs = list(tombstones)
    for fetch in readable:
        if fetch.unit_id in threshold_failed:
            continue
        for item in fetch.items:
            if item.status == "cancelled":
                current.pop(item.id, None)
                continue
            if item.booking is None:
                raise NormalizeError("booking")
            booking, kept_tombs = _reuse_visitor(stored, item, kept_tombs)
            current[item.id] = booking
        if not transport_failed:
            for booking in suspicious[fetch.unit_id]:
                current.pop(booking.id, None)

    for booking in stored.values():
        if booking.id in current or not booking.visitor_id:
            continue
        if any(tomb.booking_id == booking.id for tomb in kept_tombs):
            continue
        kept_tombs.append(Tombstone(booking.id, booking.visitor_id, booking.unit_id))

    previously = {booking_id for booking_id, booking in stored.items() if booking.applied and booking_id in current}
    overlapped = resolve_overlaps(current, list(units or []), previously)
    final = _apply_pending(stored, overlapped)
    events = _events(stored, final)
    failed = frozenset(transport_failed | threshold_failed)
    succeeded = frozenset(fetch.unit_id for fetch in readable if fetch.unit_id not in threshold_failed)
    return ReconcileResult(final, tuple(kept_tombs), tuple(events), succeeded, failed)


def drop_expired(
    bookings: dict[str, Booking],
    today: date,
    retention_days: int,
) -> tuple[dict[str, Booking], tuple[Booking, ...]]:
    """Remove bookings whose window ended before the retention date."""

    limit = today - timedelta(days=retention_days)
    kept: dict[str, Booking] = {}
    expired: list[Booking] = []
    for booking_id, booking in bookings.items():
        if booking.window_end.date() < limit:
            expired.append(booking)
        else:
            kept[booking_id] = booking
    return kept, tuple(expired)


def phase_for(
    now: datetime,
    windows: list[tuple[datetime, datetime]],
    lead: timedelta | None,
    frost_forced: bool,
    vacancy: timedelta | None,
) -> str:
    """Phase of one circuit at `now`. Comfort wins over preheat and frost."""

    if lead is None:
        lead = timedelta(0)
    for start, end in windows:
        if start <= now < end:
            return COMFORT
    for start, _end in windows:
        if start - lead <= now < start:
            return PREHEAT
    if frost_forced:
        return FROST
    if vacancy is not None and _long_vacancy(now, windows, vacancy):
        return FROST
    return SETBACK


def presence_on(
    bookings: list[Booking],
    zone_ids: set[str],
    today: date,
    zone: tzinfo,
    zones_for_unit,
) -> bool:
    """True on each local day from arrival through departure, both included."""

    for booking in bookings:
        if not counts(booking):
            continue
        if not (zones_for_unit(booking.unit_id) & zone_ids):
            continue
        start = booking.window_start.astimezone(zone).date()
        end = booking.window_end.astimezone(zone).date()
        if start <= today <= end:
            return True
    return False


def resources_from_access(doors: object, groups: object, topology: object = None) -> list[dict]:
    """Return doors and door groups with the ids the visitor API expects."""

    resources: list[dict] = []
    seen: set[tuple[str, str]] = set()

    def add(item: object, kind: str) -> None:
        if not isinstance(item, dict) or item.get("id") in (None, ""):
            return
        resource_id = str(item["id"])
        key = (kind, resource_id)
        if key in seen:
            return
        seen.add(key)
        name = str(item.get("name") or "").strip() or resource_id
        full = str(item.get("full_name") or "").strip()
        resources.append({"id": resource_id, "type": kind, "name": name, "label": full or name})

    for item in doors if isinstance(doors, list) else []:
        add(item, "door")
    for item in groups if isinstance(groups, list) else []:
        if _building_group(item):
            continue
        add(item, "door_group")
    for item in topology if isinstance(topology, list) else []:
        if _building_group(item):
            continue
        if isinstance(item, dict) and str(item.get("type") or "") in ("access", "door_group"):
            add(item, "door_group")
    return resources


def _building_group(item: object) -> bool:
    """The building group is UniFi's 'all doors' location."""

    return isinstance(item, dict) and str(item.get("type") or "") == "building"


def doors_for(unit_id: str, units: list[dict], doors: list[dict]) -> list[dict]:
    """Doors whose zones intersect the unit's zones."""

    zones = _zones(unit_id, units)
    selected = []
    for door in doors:
        if zones & set(door.get("zone_ids") or []):
            selected.append({"id": door["resource_id"], "type": door["resource_type"]})
    return selected


def mapping_fingerprint(units: list, doors: list) -> str:
    """Hash of the configuration that decides a visitor's doors."""

    payload = {"revision": 3, "units": units, "doors": doors}
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(raw.encode()).hexdigest()


def mark_mapping_change(
    bookings: dict[str, Booking],
    previous: str | None,
    current: str,
) -> dict[str, Booking]:
    """Mark visitors for a rewrite when doors or unit zones changed."""

    if not previous or previous == current:
        return bookings
    updated: dict[str, Booking] = {}
    for booking_id, booking in bookings.items():
        if visitor_desired(booking) or booking.visitor_id:
            updated[booking_id] = replace(booking, access_pending=True)
        else:
            updated[booking_id] = booking
    return updated


def access_actions(bookings: dict[str, Booking], tombstones: list[Tombstone]) -> list[AccessAction]:
    """Soll-Ist actions. A stored visitor that is still correct is skipped."""

    actions: list[AccessAction] = []
    for booking in bookings.values():
        if visitor_desired(booking) and not booking.visitor_id:
            actions.append(AccessAction("create", booking.id))
        elif visitor_desired(booking) and booking.visitor_id and booking.access_pending:
            actions.append(AccessAction("update", booking.id, booking.visitor_id))
        elif booking.visitor_id and not visitor_desired(booking):
            actions.append(AccessAction("revoke", booking.id, booking.visitor_id))
    for tomb in tombstones:
        actions.append(AccessAction("delete", tomb.booking_id, tomb.visitor_id))
    return actions


def circuit_windows(
    bookings: dict[str, Booking],
    zone_ids: set[str],
    zones_for_unit,
) -> tuple[list[tuple[datetime, datetime]], list[str]]:
    """Windows and ids of counted bookings that touch the circuit."""

    windows: list[tuple[datetime, datetime]] = []
    identifiers: list[str] = []
    for booking in bookings.values():
        if not counts(booking):
            continue
        if not (zones_for_unit(booking.unit_id) & zone_ids):
            continue
        windows.append((booking.window_start, booking.window_end))
        identifiers.append(booking.id)
    return windows, identifiers


def _clock_from(items: list, code: str) -> time | None:
    if not code:
        return None
    return parse_clock(info_text(items, code))


def private_words(raw: str) -> tuple[str, ...]:
    """One check word per line. Commas on the same line also separate words."""

    words: list[str] = []
    for line in raw.replace(",", "\n").splitlines():
        word = line.strip()
        if word:
            words.append(word)
    return tuple(words)


def _contains(haystack: str, word: str, *, case_sensitive: bool) -> bool:
    if case_sensitive:
        return word in haystack
    return word.casefold() in haystack.casefold()


def info_code_present(items: object, code: str) -> bool:
    """True when the info code exists. The text is irrelevant."""

    if not code or not isinstance(items, list):
        return False
    wanted = code.strip().casefold()
    return any(
        isinstance(item, dict) and str(item.get("code") or "").strip().casefold() == wanted
        for item in items
    )


def _is_private(notes: str, items: list, settings: NormalizeSettings) -> bool:
    if any(_contains(notes, word, case_sensitive=settings.private_case_sensitive) for word in settings.private_words):
        return True
    return info_code_present(items, settings.private_code)


def _features(notes: str, items: list, settings: NormalizeSettings) -> dict[str, str]:
    found: dict[str, str] = {}
    for spec in settings.features:
        marker = spec.notes_text.strip()
        if marker and marker.casefold() in notes.casefold():
            found[spec.name] = marker
            continue
        if (
            spec.info_code
            and settings.pin_code
            and spec.info_code.casefold() == settings.pin_code.casefold()
        ):
            continue
        text = info_text(items, spec.info_code) if spec.info_code else None
        if text:
            found[spec.name] = text
    return found


def _in_window(booking: Booking, start: date, end: date) -> bool:
    return booking.window_end.date() >= start and booking.window_start.date() <= end


def _reuse_visitor(
    stored: dict[str, Booking],
    item: FetchItem,
    tombstones: list[Tombstone],
) -> tuple[Booking, list[Tombstone]]:
    assert item.booking is not None
    old = stored.get(item.id)
    tomb = next((entry for entry in tombstones if entry.booking_id == item.id), None)
    visitor_id = None
    if old and old.visitor_id:
        visitor_id = old.visitor_id
    elif tomb is not None:
        visitor_id = tomb.visitor_id
    booking = replace(
        item.booking,
        visitor_id=visitor_id,
        access_pending=old.access_pending if old else bool(visitor_id),
        applied=old.applied if old else True,
        conflict=old.conflict if old else False,
    )
    remaining = [entry for entry in tombstones if entry.booking_id != item.id]
    return booking, remaining


def _zones(unit_id: str, units: list[dict]) -> set[str]:
    for unit in units:
        if unit.get("id") == unit_id:
            return set(unit.get("zone_ids") or [])
    return set()


def _overlaps(left: Booking, right: Booking, zones_for) -> bool:
    if left.id == right.id:
        return False
    if left.window_end <= right.window_start or right.window_end <= left.window_start:
        return False
    left_zones = zones_for(left.unit_id)
    right_zones = zones_for(right.unit_id)
    if not left_zones or not right_zones or not (left_zones & right_zones):
        return False
    if len(left_zones) > 1 and right_zones < left_zones:
        return True
    if len(right_zones) > 1 and left_zones < right_zones:
        return True
    return False


def resolve_overlaps(
    bookings: dict[str, Booking],
    units: list[dict],
    previously_applied: set[str],
) -> dict[str, Booking]:
    """Reject a new combined-unit overlap and keep the booking already applied."""

    def zones_for(unit_id: str) -> set[str]:
        return _zones(unit_id, units)

    chosen = [booking for booking in bookings.values() if booking.id in previously_applied]
    chosen_ids = {booking.id for booking in chosen}
    ordered = sorted(bookings.values(), key=lambda booking: (len(zones_for(booking.unit_id)) > 1, booking.id))
    rejected: set[str] = set()
    for booking in ordered:
        if booking.id in chosen_ids:
            continue
        if any(_overlaps(booking, other, zones_for) for other in chosen):
            rejected.add(booking.id)
            continue
        chosen.append(booking)
        chosen_ids.add(booking.id)
    resolved: dict[str, Booking] = {}
    for booking_id, booking in bookings.items():
        if booking_id in rejected:
            resolved[booking_id] = replace(booking, applied=False, conflict=True)
        else:
            resolved[booking_id] = replace(booking, applied=True, conflict=False)
    return resolved


def _apply_pending(stored: dict[str, Booking], bookings: dict[str, Booking]) -> dict[str, Booking]:
    final: dict[str, Booking] = {}
    for booking_id, booking in bookings.items():
        old = stored.get(booking_id)
        if old is None:
            pending = True if booking.visitor_id else visitor_desired(booking)
            final[booking_id] = replace(booking, access_pending=pending)
            continue
        changed = content_checksum(old) != content_checksum(booking)
        pending = old.access_pending
        if visitor_desired(booking) and not booking.visitor_id:
            pending = True
        elif changed and (visitor_desired(booking) or booking.visitor_id):
            pending = True
        elif booking.visitor_id and not visitor_desired(booking):
            pending = True
        final[booking_id] = replace(booking, access_pending=pending)
    return final


def _events(stored: dict[str, Booking], current: dict[str, Booking]) -> list[dict]:
    events: list[dict] = []
    for booking_id, booking in current.items():
        old = stored.get(booking_id)
        if old is None:
            events.append({"type": "created", **public_fields(booking)})
        elif content_checksum(old) != content_checksum(booking):
            events.append({"type": "updated", **public_fields(booking), "previous": public_fields(old)})
    for booking_id, old in stored.items():
        if booking_id not in current:
            events.append({"type": "removed", **public_fields(old)})
    return events


def _long_vacancy(now: datetime, windows: list[tuple[datetime, datetime]], vacancy: timedelta) -> bool:
    previous = [end for _start, end in windows if end <= now]
    upcoming = [start for start, _end in windows if start > now]
    if not previous and not upcoming:
        return True
    if upcoming and min(upcoming) - now < vacancy:
        return False
    if previous and now - max(previous) < vacancy:
        return False
    return True
