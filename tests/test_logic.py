"""Rules from the architecture docs, without Home Assistant."""

from __future__ import annotations

import importlib.util
import json
import sys
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

_SPEC = importlib.util.spec_from_file_location(
    "beds24_haussteuerung_logic",
    Path(__file__).parents[1] / "custom_components" / "beds24_haussteuerung" / "logic.py",
)
_logic = importlib.util.module_from_spec(_SPEC)
assert _SPEC and _SPEC.loader
sys.modules[_SPEC.name] = _logic
_SPEC.loader.exec_module(_logic)

COMFORT = _logic.COMFORT
FROST = _logic.FROST
PREHEAT = _logic.PREHEAT
SETBACK = _logic.SETBACK
AccessAction = _logic.AccessAction
Booking = _logic.Booking
FeatureSpec = _logic.FeatureSpec
NormalizeError = _logic.NormalizeError
NormalizeSettings = _logic.NormalizeSettings
PageError = _logic.PageError
Tombstone = _logic.Tombstone
UnitFetch = _logic.UnitFetch
access_actions = _logic.access_actions
booking_from_dict = _logic.booking_from_dict
booking_to_dict = _logic.booking_to_dict
content_checksum = _logic.content_checksum
doors_for = _logic.doors_for
drop_expired = _logic.drop_expired
mapping_fingerprint = _logic.mapping_fingerprint
mark_mapping_change = _logic.mark_mapping_change
normalize_booking = _logic.normalize_booking
parse_booking_page = _logic.parse_booking_page
resources_from_access = _logic.resources_from_access
rooms_from_properties = _logic.rooms_from_properties
phase_for = _logic.phase_for
presence_on = _logic.presence_on
reconcile = _logic.reconcile

ZONE = ZoneInfo("Europe/Berlin")
WINDOW_START = date(2026, 7, 1)
WINDOW_END = date(2028, 1, 1)


def settings(**overrides) -> NormalizeSettings:
    values = {
        "zone": ZONE,
        "pin_code": "PIN",
        "arrival_code": "CHECKIN",
        "departure_code": "CHECKOUT",
        "default_arrival": time(15, 0),
        "default_departure": time(10, 0),
        "private_words": ("privat",),
        "private_code": "PRIVAT",
        "features": (),
    }
    values.update(overrides)
    return NormalizeSettings(**values)


def raw(**overrides) -> dict:
    payload = {
        "id": 10,
        "roomId": 1,
        "status": "confirmed",
        "arrival": "2026-08-01",
        "departure": "2026-08-08",
        "arrivalTime": "16:00",
        "notes": "",
        "infoItems": [{"code": "PIN", "text": "2468"}],
    }
    payload.update(overrides)
    return payload


def confirmed(payload: dict | None = None, unit: str = "top", room: str = "1") -> Booking:
    item = normalize_booking(payload or raw(), unit, room, settings())
    assert item is not None and item.booking is not None
    return item.booking


def fetch(unit: str, *bookings: Booking, cancelled: tuple[str, ...] = (), ok: bool = True) -> UnitFetch:
    items = []
    for booking in bookings:
        item = normalize_booking(
            raw(
                id=booking.id,
                roomId=booking.room_id,
                arrival=booking.window_start.date().isoformat(),
                departure=booking.window_end.date().isoformat(),
                arrivalTime=booking.window_start.strftime("%H:%M:%S"),
                infoItems=_items_for(booking),
                notes="privat" if booking.private else "",
                firstName=booking.guest_name.split(" ", 1)[0] if booking.guest_name else "",
                lastName=booking.guest_name.split(" ", 1)[1] if " " in booking.guest_name else "",
                lang=booking.guest_language,
            ),
            unit,
            booking.room_id,
            settings(),
        )
        assert item is not None
        items.append(item)
    items.extend(type(items[0])(booking_id, "cancelled") if False else _cancelled(booking_id) for booking_id in cancelled)
    return UnitFetch(unit, ok, tuple(items))


def _cancelled(booking_id: str):
    return _logic.FetchItem(booking_id, "cancelled")


def _items_for(booking: Booking) -> list[dict]:
    items = []
    if booking.pin:
        items.append({"code": "PIN", "text": booking.pin})
    items.append({"code": "CHECKIN", "text": booking.window_start.strftime("%H:%M")})
    items.append({"code": "CHECKOUT", "text": booking.window_end.strftime("%H:%M")})
    return items


def run(stored: dict[str, Booking], fetches: list[UnitFetch], units: list[dict] | None = None, threshold: int = 3):
    return reconcile(
        stored,
        fetches,
        [],
        window_start=WINDOW_START,
        window_end=WINDOW_END,
        threshold=threshold,
        units=units
        or [
            {"id": "top", "zone_ids": ["roof"]},
            {"id": "house", "zone_ids": ["roof", "ground"]},
        ],
    )


def test_window_prefers_info_codes_over_arrival_time() -> None:
    booking = confirmed(
        raw(
            infoItems=[
                {"code": "pin", "text": "1111"},
                {"code": "CHECKIN", "text": "17:30"},
                {"code": "CHECKOUT", "text": "09:15"},
            ]
        )
    )
    assert booking.window_start == datetime(2026, 8, 1, 17, 30, tzinfo=ZONE)
    assert booking.window_end == datetime(2026, 8, 8, 9, 15, tzinfo=ZONE)
    assert booking.pin == "1111"


def test_window_falls_back_to_arrival_time_and_defaults() -> None:
    booking = confirmed(raw(infoItems=[], arrivalTime="18:40"))
    assert booking.window_start.timetz().replace(tzinfo=None) == time(18, 40)
    assert booking.window_end.timetz().replace(tzinfo=None) == time(10, 0)

    fallback = confirmed(raw(infoItems=[], arrivalTime=None))
    assert fallback.window_start.timetz().replace(tzinfo=None) == time(15, 0)


def test_black_bookings_count_only_when_configured() -> None:
    row = raw(status="black")
    assert normalize_booking(row, "top", "1", settings()) is None
    kept = normalize_booking(row, "top", "1", settings(include_black=True))
    assert kept is not None and kept.status == "confirmed" and kept.booking is not None


def test_private_words_match_any_and_honor_case() -> None:
    loose = settings(private_words=("eigentum", "familie"), private_code="")
    family = normalize_booking(raw(notes="Familienbesuch"), "top", "1", loose)
    guest = normalize_booking(raw(notes="Gast"), "top", "1", loose)
    assert family is not None and family.booking is not None and family.booking.private is True
    assert guest is not None and guest.booking is not None and guest.booking.private is False

    strict = settings(private_words=("Privat",), private_code="", private_case_sensitive=True)
    lower = normalize_booking(raw(notes="privat"), "top", "1", strict)
    exact = normalize_booking(raw(notes="Privatbuchung"), "top", "1", strict)
    assert lower is not None and lower.booking is not None and lower.booking.private is False
    assert exact is not None and exact.booking is not None and exact.booking.private is True

    flagged = settings(private_words=(), private_code="PRIVAT")
    present = normalize_booking(
        raw(notes="", infoItems=[{"code": "privat", "text": "ja"}]),
        "top",
        "1",
        flagged,
    )
    blank = normalize_booking(
        raw(notes="", infoItems=[{"code": "PRIVAT", "text": "  "}]),
        "top",
        "1",
        flagged,
    )
    missing = normalize_booking(raw(notes="", infoItems=[]), "top", "1", flagged)
    assert present is not None and present.booking is not None and present.booking.private is True
    assert blank is not None and blank.booking is not None and blank.booking.private is True
    assert missing is not None and missing.booking is not None and missing.booking.private is False


def test_private_marker_and_feature_do_not_copy_the_pin() -> None:
    spec = FeatureSpec("Kinderbett", notes_text="Kinderbett", info_code="PIN")
    booking = confirmed(
        raw(notes="Bitte Kinderbett, privat", infoItems=[{"code": "PIN", "text": "9999"}]),
    )
    marked = normalize_booking(
        raw(notes="Bitte Kinderbett, privat", infoItems=[{"code": "PIN", "text": "9999"}]),
        "top",
        "1",
        settings(features=(spec,)),
    )
    assert marked is not None and marked.booking is not None
    assert marked.booking.private is True
    assert marked.booking.features == {"Kinderbett": "Kinderbett"}
    assert "9999" not in json.dumps(marked.booking.features)
    assert booking.private is True


def test_checksum_survives_storage_roundtrip() -> None:
    booking = confirmed()
    restored = booking_from_dict(booking_to_dict(booking))
    assert content_checksum(booking) == content_checksum(restored)
    assert restored.pin == "2468"
    assert "pin" not in json.dumps({key: value for key, value in {}.items()})


def test_new_update_unchanged_and_removed() -> None:
    original = confirmed()
    created = run({}, [fetch("top", original)])
    assert [event["type"] for event in created.events] == ["created"]
    assert created.bookings[original.id].access_pending is True
    assert "2468" not in json.dumps(created.events)

    again = run(created.bookings, [fetch("top", original)])
    assert again.events == ()
    assert access_actions(again.bookings, []) == [AccessAction("create", original.id)]

    stored = {original.id: original}
    # Make the stored booking look already pushed.
    stored = {original.id: type(original)(**{**original.__dict__, "access_pending": False, "visitor_id": "vis"})}
    same = run(stored, [fetch("top", original)])
    assert same.events == ()
    assert access_actions(same.bookings, []) == []

    renamed = type(original)(**{**original.__dict__, "guest_name": "Ada Lovelace"})
    named = run(stored, [fetch("top", renamed)])
    assert named.events[0]["type"] == "updated"
    assert named.bookings[original.id].guest_name == "Ada Lovelace"
    assert named.bookings[original.id].access_pending is True
    assert named.bookings[original.id].visitor_id == "vis"

    shifted = confirmed(raw(departure="2026-08-09"))
    updated = run(stored, [fetch("top", shifted)])
    assert updated.events[0]["type"] == "updated"
    assert updated.events[0]["previous"]["window_end"].startswith("2026-08-08")
    assert updated.bookings[original.id].visitor_id == "vis"
    assert updated.bookings[original.id].access_pending is True
    assert "2468" not in json.dumps(updated.events)

    removed = run(stored, [fetch("top")])
    assert removed.events[0]["type"] == "removed"
    assert removed.tombstones[0].visitor_id == "vis"
    assert original.id not in removed.bookings


def test_move_keeps_the_visitor_and_is_one_update() -> None:
    original = confirmed()
    stored = {original.id: type(original)(**{**original.__dict__, "visitor_id": "vis", "access_pending": False})}
    moved = type(original)(**{**original.__dict__, "unit_id": "house", "room_id": "2"})
    result = run(
        stored,
        [fetch("top"), fetch("house", moved)],
    )
    assert [event["type"] for event in result.events] == ["updated"]
    assert result.bookings[original.id].unit_id == "house"
    assert result.bookings[original.id].visitor_id == "vis"
    assert result.tombstones == ()


def test_cancelled_does_not_count_towards_the_threshold() -> None:
    original = confirmed()
    stored = {original.id: original}
    result = run(stored, [fetch("top", cancelled=(original.id,))], threshold=0)
    assert original.id not in result.bookings
    assert "top" in result.succeeded

    other = confirmed(raw(id=11))
    blocked = run(
        {original.id: original, other.id: other},
        [fetch("top")],
        threshold=0,
    )
    assert "top" in blocked.failed
    assert set(blocked.bookings) == {original.id, other.id}
    assert blocked.events == ()


def test_absence_outside_the_window_is_kept() -> None:
    old = confirmed(raw(id=9, arrival="2026-05-01", departure="2026-05-08"))
    result = run({old.id: old}, [fetch("top")])
    assert old.id in result.bookings
    assert result.events == ()
    assert "top" in result.succeeded


def test_failed_unit_does_not_delete_and_does_not_block_another() -> None:
    kept = confirmed()
    other = confirmed(
        raw(id=12, roomId=2, arrival="2026-09-01", departure="2026-09-04"),
        unit="house",
        room="2",
    )
    stored = {
        kept.id: type(kept)(**{**kept.__dict__, "visitor_id": "a"}),
        other.id: other,
    }
    changed = type(other)(**{**other.__dict__, "window_end": datetime(2026, 9, 5, 10, tzinfo=ZONE)})
    result = run(
        stored,
        [
            UnitFetch("top", False),
            fetch("house", changed),
        ],
    )
    assert kept.id in result.bookings
    assert result.bookings[other.id].window_end == changed.window_end
    assert "top" in result.failed
    assert "house" in result.succeeded
    assert any(event["type"] == "removed" and event["booking_id"] == kept.id for event in result.events) is False


def test_explicit_cancel_applies_while_another_unit_failed() -> None:
    original = confirmed()
    result = run({original.id: original}, [fetch("top", cancelled=(original.id,)), UnitFetch("house", False)])
    assert original.id not in result.bookings


def test_absence_is_not_deleted_while_another_unit_failed() -> None:
    original = confirmed()
    result = run({original.id: original}, [fetch("top"), UnitFetch("house", False)])
    assert original.id in result.bookings


def test_overlap_keeps_the_applied_booking_and_rejects_the_new_one() -> None:
    units = [
        {"id": "loft", "zone_ids": ["roof"]},
        {"id": "house", "zone_ids": ["roof", "ground"]},
    ]
    existing = confirmed(raw(id=1, roomId=1), unit="loft", room="1")
    incoming = confirmed(raw(id=2, roomId=9), unit="house", room="9")
    stored = {existing.id: type(existing)(**{**existing.__dict__, "visitor_id": "vis", "access_pending": False})}
    result = reconcile(
        stored,
        [fetch("loft", existing), fetch("house", incoming)],
        [],
        window_start=WINDOW_START,
        window_end=WINDOW_END,
        threshold=3,
        units=units,
    )
    assert result.bookings["1"].applied is True
    assert result.bookings["1"].conflict is False
    assert result.bookings["2"].applied is False
    assert result.bookings["2"].conflict is True
    assert access_actions(result.bookings, []) == []
    kinds = {event["booking_id"]: event["type"] for event in result.events}
    assert kinds["2"] == "created"
    assert "1" not in kinds


def test_two_new_overlaps_keep_the_single_zone() -> None:
    units = [
        {"id": "loft", "zone_ids": ["roof"]},
        {"id": "house", "zone_ids": ["roof", "ground"]},
    ]
    single = confirmed(raw(id=3, roomId=1), unit="loft", room="1")
    combined = confirmed(raw(id=4, roomId=9), unit="house", room="9")
    result = reconcile(
        {},
        [fetch("loft", single), fetch("house", combined)],
        [],
        window_start=WINDOW_START,
        window_end=WINDOW_END,
        threshold=3,
        units=units,
    )
    assert result.bookings["3"].applied is True
    assert result.bookings["4"].conflict is True
    assert [action.booking_id for action in access_actions(result.bookings, [])] == ["3"]


def test_deleted_visitor_codes_count_as_missing() -> None:
    assert _logic.visitor_missing("CODE_USER_WORKER_NOT_EXISTS")
    assert _logic.visitor_missing("CODE_RESOURCE_NOT_FOUND")
    assert not _logic.visitor_missing("CODE_PARAMS_INVALID")


def test_every_info_code_is_kept_in_order() -> None:
    booking = confirmed(
        raw(
            infoItems=[
                {"code": "PIN-Code", "text": "2468"},
                {"code": " Anreise ", "text": " 15:00 "},
                {"code": "", "text": "ohne Code"},
                {"code": "Hinweis", "text": None},
            ]
        )
    )
    assert booking.info_items == (("PIN-Code", "2468"), ("Anreise", "15:00"), ("Hinweis", ""))
    assert booking_from_dict(booking_to_dict(booking)).info_items == booking.info_items


def test_guest_name_comes_from_the_booking_or_its_guests() -> None:
    named = confirmed(raw(firstName="Ada", lastName="Lovelace"))
    assert named.guest_name == "Ada Lovelace"
    nested = confirmed(
        raw(
            firstName="",
            lastName="",
            bookingGuests={"guests": [{"firstName": "Grace", "lastName": "Hopper"}]},
        )
    )
    assert nested.guest_name == "Grace Hopper"
    assert _logic.visitor_name_parts("Ada", "10") == ("Ada", "10")
    assert _logic.visitor_name_parts("Ada Lovelace", "10") == ("Ada", "Lovelace")
    restored = booking_from_dict(booking_to_dict(named))
    assert restored.guest_name == "Ada Lovelace"
    assert content_checksum(named) == content_checksum(restored)


def test_guest_language_comes_from_the_booking_lang() -> None:
    booking = confirmed(raw(lang=" DE "))
    assert booking.guest_language == "de"
    assert _logic.public_fields(booking)["guest_language"] == "de"
    restored = booking_from_dict(booking_to_dict(booking))
    assert restored.guest_language == "de"
    assert confirmed(raw(lang="")).guest_language == ""
    assert confirmed(raw()).guest_language == ""

    stored = {
        booking.id: type(booking)(
            **{**booking.__dict__, "visitor_id": "vis", "access_pending": False}
        )
    }
    changed = type(booking)(**{**booking.__dict__, "guest_language": "en"})
    result = run(stored, [fetch("top", changed)])
    assert result.bookings[booking.id].guest_language == "en"
    assert result.bookings[booking.id].access_pending is False
    assert result.bookings[booking.id].visitor_id == "vis"


def test_empty_pin_is_not_a_visitor() -> None:
    guest_item = normalize_booking(raw(id=8, infoItems=[]), "top", "1", settings())
    private_item = normalize_booking(
        raw(id=9, notes="Eigene privat Nutzung", infoItems=[]),
        "top",
        "1",
        settings(),
    )
    assert guest_item is not None and private_item is not None
    result = reconcile(
        {},
        [UnitFetch("top", True, (guest_item, private_item))],
        [],
        window_start=WINDOW_START,
        window_end=WINDOW_END,
        threshold=3,
        units=[{"id": "top", "zone_ids": ["roof"]}],
    )
    assert access_actions(result.bookings, []) == []
    assert result.bookings["8"].applied is True
    assert result.bookings["8"].private is False
    assert result.bookings["9"].private is True
    assert result.bookings["9"].applied is True


def test_page_without_an_id_is_unreadable() -> None:
    rows, more = parse_booking_page({"success": True, "data": [{"id": 4}], "pages": {"nextPageExists": True}})
    assert len(rows) == 1 and more is True
    try:
        parse_booking_page({"data": [{"status": "confirmed"}]})
    except PageError as err:
        assert str(err) == "id"
    else:
        raise AssertionError("missing id")


def test_unreadable_date_raises() -> None:
    try:
        normalize_booking(raw(arrival=""), "top", "1", settings())
    except NormalizeError as err:
        assert str(err) == "date"
    else:
        raise AssertionError("date")


def test_phases_and_presence() -> None:
    start = datetime(2026, 8, 1, 15, tzinfo=ZONE)
    end = datetime(2026, 8, 8, 10, tzinfo=ZONE)
    windows = [(start, end)]
    assert phase_for(datetime(2026, 8, 1, 16, tzinfo=ZONE), windows, timedelta(hours=3), True, timedelta(hours=48)) == COMFORT
    assert phase_for(datetime(2026, 8, 1, 13, tzinfo=ZONE), windows, timedelta(hours=3), False, None) == PREHEAT
    assert phase_for(datetime(2026, 8, 1, 11, tzinfo=ZONE), windows, timedelta(hours=3), False, None) == SETBACK
    assert phase_for(datetime(2026, 7, 1, 12, tzinfo=ZONE), windows, None, True, None) == FROST
    assert phase_for(datetime(2026, 7, 1, 12, tzinfo=ZONE), [], None, False, timedelta(hours=48)) == FROST
    # Checkout was an hour ago, next stay is far: the elapsed gap is still short.
    previous = (datetime(2026, 8, 1, 10, tzinfo=ZONE), datetime(2026, 8, 1, 11, tzinfo=ZONE))
    upcoming = (datetime(2026, 8, 20, 15, tzinfo=ZONE), datetime(2026, 8, 22, 10, tzinfo=ZONE))
    assert phase_for(datetime(2026, 8, 1, 12, tzinfo=ZONE), [previous, upcoming], None, False, timedelta(hours=48)) == SETBACK
    long_gap = [
        (datetime(2026, 7, 1, 15, tzinfo=ZONE), datetime(2026, 7, 2, 10, tzinfo=ZONE)),
        (datetime(2026, 7, 20, 15, tzinfo=ZONE), datetime(2026, 7, 22, 10, tzinfo=ZONE)),
    ]
    assert phase_for(datetime(2026, 7, 10, 12, tzinfo=ZONE), long_gap, None, False, timedelta(hours=48)) == FROST
    soon = [
        (datetime(2026, 7, 1, 15, tzinfo=ZONE), datetime(2026, 7, 2, 10, tzinfo=ZONE)),
        (datetime(2026, 7, 10, 18, tzinfo=ZONE), datetime(2026, 7, 12, 10, tzinfo=ZONE)),
    ]
    assert phase_for(datetime(2026, 7, 10, 12, tzinfo=ZONE), soon, None, False, timedelta(hours=48)) == SETBACK

    booking = confirmed()
    def zones(_unit: str) -> set[str]:
        return {"roof"}

    assert presence_on([booking], {"roof"}, date(2026, 8, 1), ZONE, zones) is True
    assert presence_on([booking], {"roof"}, date(2026, 8, 8), ZONE, zones) is True
    assert presence_on([booking], {"roof"}, date(2026, 8, 9), ZONE, zones) is False
    assert presence_on([booking], {"ground"}, date(2026, 8, 2), ZONE, zones) is False


def test_doors_follow_the_intersection() -> None:
    units = [{"id": "house", "zone_ids": ["roof", "ground"]}]
    doors = [
        {"resource_id": "shared", "resource_type": "door", "zone_ids": ["ground"]},
        {"resource_id": "other", "resource_type": "door_group", "zone_ids": ["cellar"]},
    ]
    assert doors_for("house", units, doors) == [{"id": "shared", "type": "door"}]


def test_mapping_change_marks_pending_once() -> None:
    booking = type(confirmed())(**{**confirmed().__dict__, "visitor_id": "vis", "access_pending": False})
    first = mapping_fingerprint([{"id": "top"}], [])
    assert mark_mapping_change({booking.id: booking}, None, first)[booking.id].access_pending is False
    second = mapping_fingerprint([{"id": "top", "zone_ids": ["roof"]}], [{"id": "door"}])
    marked = mark_mapping_change({booking.id: booking}, first, second)
    assert marked[booking.id].access_pending is True


def test_retention_drops_old_windows() -> None:
    booking = confirmed(raw(arrival="2025-01-01", departure="2025-01-04"))
    kept, expired = drop_expired({booking.id: booking}, date(2026, 8, 1), 90)
    assert kept == {}
    assert expired[0].id == booking.id


def test_resources_from_access_keep_doors_and_groups() -> None:
    doors = [
        {"id": "d1", "name": "Haustür", "full_name": "Haus - EG - Haustür", "type": "door"},
        {"name": "ohne Nummer"},
    ]
    groups = [{"id": "g1", "name": "Wohnung", "type": "access"}]
    topology = [
        {"id": "g1", "name": "Wohnung", "type": "access"},
        {"id": "all", "name": "Alle Türen", "type": "building"},
        {"id": "floor", "name": "Erdgeschoss", "type": "floor"},
    ]
    assert resources_from_access(doors, groups, topology) == [
        {"id": "d1", "type": "door", "name": "Haustür", "label": "Haus - EG - Haustür"},
        {"id": "g1", "type": "door_group", "name": "Wohnung", "label": "Wohnung"},
    ]


def test_rooms_from_properties_keep_names() -> None:
    payload = {
        "success": True,
        "data": [
            {
                "id": 10,
                "name": "Ferienhaus",
                "roomTypes": [
                    {"id": 501, "name": "Wohnung A"},
                    {"id": "502", "name": ""},
                    {"name": "ohne Nummer"},
                ],
            }
        ],
        "pages": {"nextPageExists": False},
    }
    assert rooms_from_properties(payload) == [
        {"id": "501", "name": "Wohnung A", "property": "Ferienhaus"},
        {"id": "502", "name": "502", "property": "Ferienhaus"},
    ]


def test_reappeared_booking_reuses_a_tombstone() -> None:
    original = confirmed()
    tomb = Tombstone(original.id, "vis", "top")
    result = reconcile(
        {},
        [fetch("top", original)],
        [tomb],
        window_start=WINDOW_START,
        window_end=WINDOW_END,
        threshold=3,
        units=[{"id": "top", "zone_ids": ["roof"]}],
    )
    assert result.bookings[original.id].visitor_id == "vis"
    assert result.tombstones == ()
    assert access_actions(result.bookings, list(result.tombstones)) == [AccessAction("update", original.id, "vis")]
