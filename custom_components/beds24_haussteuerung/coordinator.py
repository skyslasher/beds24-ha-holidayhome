"""Fetch bookings, keep the last good copy, and retry visitor writes."""

from __future__ import annotations

import logging
from dataclasses import replace
from datetime import datetime, time, timedelta

from homeassistant.components.persistent_notification import async_create, async_dismiss
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .beds24 import Beds24AuthError, Beds24Client, Beds24Error
from .const import (
    ACCESS_RETRY_MINUTES,
    DOMAIN,
    EVENT_CREATED,
    EVENT_REMOVED,
    EVENT_UPDATED,
    LOCAL_UPDATE_SECONDS,
    normalize_options,
)
from .logic import (
    COMFORT,
    CURRENT,
    PENDING,
    PREHEAT,
    STALE,
    UNKNOWN,
    FeatureSpec,
    NormalizeError,
    NormalizeSettings,
    Tombstone,
    UnitFetch,
    access_actions,
    add_months,
    circuit_windows,
    counts,
    doors_for,
    drop_expired,
    mapping_fingerprint,
    mark_mapping_change,
    normalize_booking,
    parse_clock,
    phase_for,
    presence_on,
    public_fields,
    reconcile,
    visitor_desired,
    visitor_name_parts,
)
from .store import LocalStore
from .unifi import UnifiAuthError, UnifiClient, UnifiError, UnifiNotFound, UnifiPinError

_LOGGER = logging.getLogger(__name__)

_EVENTS = {"created": EVENT_CREATED, "updated": EVENT_UPDATED, "removed": EVENT_REMOVED}


class HausCoordinator(DataUpdateCoordinator[dict]):
    """One coordinator owns the store, the poll, and the visitor retry."""

    def __init__(self, hass, entry, store: LocalStore, beds: Beds24Client, unifi: UnifiClient) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(seconds=LOCAL_UPDATE_SECONDS),
        )
        self.entry = entry
        self.store = store
        self.beds = beds
        self.unifi = unifi
        self._force = False
        self._last_booking: datetime | None = None
        self._last_access: datetime | None = None
        self._reauth_started = False
        self._missing_units = False
        self._pin_failures: dict[str, str] = {}
        self._doorless: set[str] = set()

    @property
    def options(self) -> dict:
        return normalize_options(self.entry.options)

    async def async_request_sync(self) -> None:
        self._force = True
        await self.async_refresh()

    async def _async_update_data(self) -> dict:
        try:
            await self._run()
        except Exception:  # noqa: BLE001 - a tick must keep the last state
            _LOGGER.exception("Abgleich fehlgeschlagen")
        return self.public_state()

    async def _run(self) -> None:
        force = self._force
        self._force = False
        now = dt_util.utcnow()
        options = self.options
        self._setup_notice(options)
        interval = timedelta(minutes=max(1, int(options["scan_interval_minutes"])))
        fetched = False
        if options["units"] and (force or self._last_booking is None or now - self._last_booking >= interval):
            await self._fetch(options)
            self._last_booking = now
            fetched = True
        previous_mapping = self.store.mapping_hash
        mapping_changed = self._apply_mapping(options)
        if self.store.mapping_hash != previous_mapping:
            await self.store.async_save()
        retry = timedelta(minutes=ACCESS_RETRY_MINUTES)
        access_due = self._last_access is None or now - self._last_access >= retry
        if force or mapping_changed or access_due:
            if force or access_due:
                await self._restore_deleted()
            await self._access(options)
            self._last_access = now
        if await self._notify(options):
            await self.store.async_save()

    async def _fetch(self, options: dict) -> None:
        settings = self._settings(options)
        today = dt_util.now().date()
        start = today - timedelta(days=int(options["window_past_days"]))
        end = add_months(today, int(options["window_future_months"]))
        fetches: list[UnitFetch] = []
        auth_failed = False
        for unit in options["units"]:
            if auth_failed:
                fetches.append(UnitFetch(unit["id"], False))
                continue
            try:
                rows = await self.beds.async_fetch_room(
                    str(unit["room_id"]),
                    start.isoformat(),
                    end.isoformat(),
                    include_black=bool(options.get("include_black")),
                )
                items = []
                for row in rows:
                    item = normalize_booking(row, unit["id"], str(unit["room_id"]), settings)
                    if item is not None:
                        items.append(item)
                fetches.append(UnitFetch(unit["id"], True, tuple(items)))
            except Beds24AuthError as err:
                auth_failed = True
                self._start_reauth()
                _LOGGER.warning("beds24 hat den Token abgelehnt (%s)", err.status)
                fetches.append(UnitFetch(unit["id"], False))
            except (Beds24Error, NormalizeError) as err:
                _LOGGER.warning("Abruf für %s fehlgeschlagen (%s)", unit.get("name") or unit["id"], err)
                fetches.append(UnitFetch(unit["id"], False))
        result = reconcile(
            self.store.bookings,
            fetches,
            self.store.tombstones,
            window_start=start,
            window_end=end,
            threshold=int(options["deletion_threshold"]),
            units=options["units"],
        )
        kept, expired = drop_expired(result.bookings, today, int(options["retention_days"]))
        events = list(result.events)
        tombs = list(result.tombstones)
        for booking in expired:
            events.append({"type": "removed", **public_fields(booking)})
            if booking.visitor_id and not any(tomb.booking_id == booking.id for tomb in tombs):
                tombs.append(Tombstone(booking.id, booking.visitor_id, booking.unit_id))
        stamp = dt_util.utcnow().isoformat()
        for unit in options["units"]:
            previous = self.store.units.get(unit["id"], {"last_success": None, "stale": False})
            if unit["id"] in result.succeeded:
                self.store.units[unit["id"]] = {"last_success": stamp, "stale": False}
            elif unit["id"] in result.failed:
                self.store.units[unit["id"]] = {"last_success": previous.get("last_success"), "stale": True}
        self.store.bookings = kept
        self.store.tombstones = tombs
        await self.store.async_save()
        self._fire(events, options)

    def _apply_mapping(self, options: dict) -> bool:
        fingerprint = mapping_fingerprint(options["units"], options["doors"])
        changed = bool(self.store.mapping_hash) and self.store.mapping_hash != fingerprint
        self.store.bookings = mark_mapping_change(self.store.bookings, self.store.mapping_hash, fingerprint)
        self.store.mapping_hash = fingerprint
        return changed

    def _needs_access(self) -> bool:
        if self.store.tombstones:
            return True
        return any(action.kind for action in access_actions(self.store.bookings, self.store.tombstones))

    async def _restore_deleted(self) -> None:
        """A visitor removed in Access is created again on the next pass."""

        for booking in list(self.store.bookings.values()):
            if not booking.visitor_id or booking.access_pending or not visitor_desired(booking):
                continue
            try:
                if await self.unifi.async_visitor_exists(booking.visitor_id):
                    continue
            except UnifiAuthError as err:
                self._start_reauth()
                _LOGGER.warning("UniFi hat den Token abgelehnt (%s)", err.status)
                return
            except UnifiError:
                return
            self.store.bookings[booking.id] = replace(booking, visitor_id=None, access_pending=True)

    async def _access(self, options: dict) -> None:
        actions = access_actions(self.store.bookings, self.store.tombstones)
        if not actions:
            return
        for action in actions:
            try:
                await self._apply(action, options)
                await self.store.async_save()
            except UnifiAuthError as err:
                self._start_reauth()
                _LOGGER.warning("UniFi hat den Token abgelehnt (%s)", err.status)
                return
            except UnifiPinError as err:
                self._pin_failures[action.booking_id] = err.status
                if action.booking_id in self.store.bookings:
                    current = self.store.bookings[action.booking_id]
                    self.store.bookings[action.booking_id] = replace(current, access_pending=False)
                await self.store.async_save()
            except UnifiError as err:
                _LOGGER.warning(
                    "Zutritt %s für Buchung %s fehlgeschlagen (%s)",
                    action.kind,
                    action.booking_id,
                    err.status,
                )
                if err.stop:
                    return

    async def _apply(self, action, options: dict) -> None:
        if action.kind == "delete":
            await self._delete_quietly(action.visitor_id)
            self.store.tombstones = [
                tomb
                for tomb in self.store.tombstones
                if not (tomb.booking_id == action.booking_id and tomb.visitor_id == action.visitor_id)
            ]
            return
        booking = self.store.bookings.get(action.booking_id)
        if booking is None:
            return
        if action.kind == "revoke":
            await self._delete_quietly(booking.visitor_id)
            self.store.bookings[booking.id] = replace(booking, visitor_id=None, access_pending=False)
            return
        resources = doors_for(booking.unit_id, options["units"], options["doors"])
        if not resources:
            await self._without_doors(booking)
            return
        self._doorless.discard(booking.id)
        if not booking.visitor_id:
            visitor_id = await self._create(booking, options)
            booking = replace(booking, visitor_id=visitor_id, access_pending=True)
            self.store.bookings[booking.id] = booking
            await self.store.async_save()
        try:
            await self._push(self.store.bookings[booking.id], options)
        except UnifiNotFound:
            current = self.store.bookings[booking.id]
            self.store.bookings[booking.id] = replace(current, visitor_id=None, access_pending=True)
            await self.store.async_save()
            visitor_id = await self._create(current, options)
            current = replace(current, visitor_id=visitor_id)
            self.store.bookings[current.id] = current
            await self.store.async_save()
            await self._push(current, options)
        self._settle(booking.id)

    async def _without_doors(self, booking) -> None:
        """No matching door must not become access to every location."""

        self._doorless.add(booking.id)
        if booking.visitor_id:
            await self._delete_quietly(booking.visitor_id)
        self.store.bookings[booking.id] = replace(booking, visitor_id=None, access_pending=False)

    def _settle(self, booking_id: str) -> None:
        self._pin_failures.pop(booking_id, None)
        current = self.store.bookings[booking_id]
        self.store.bookings[booking_id] = replace(current, access_pending=False)

    def _visit_window(self, booking) -> tuple[int, int]:
        start = int(booking.window_start.timestamp())
        end = int(booking.window_end.timestamp())
        now = int(dt_util.utcnow().timestamp())
        if start < now < end:
            start = now
        return start, end

    async def _create(self, booking, options: dict) -> str:
        first_name, last_name = visitor_name_parts(booking.guest_name, booking.id)
        start, end = self._visit_window(booking)
        return await self.unifi.async_create_visitor(
            first_name,
            last_name,
            start,
            end,
            doors_for(booking.unit_id, options["units"], options["doors"]),
        )

    async def _push(self, booking, options: dict) -> None:
        resources = doors_for(booking.unit_id, options["units"], options["doors"])
        assert booking.visitor_id is not None
        first_name, last_name = visitor_name_parts(booking.guest_name, booking.id)
        start, end = self._visit_window(booking)
        await self.unifi.async_update_visitor(
            booking.visitor_id,
            first_name,
            last_name,
            start,
            end,
            resources,
        )
        if booking.pin:
            await self.unifi.async_assign_pin(booking.visitor_id, booking.pin)

    async def _delete_quietly(self, visitor_id: str | None) -> None:
        if not visitor_id:
            return
        try:
            await self.unifi.async_delete_visitor(visitor_id)
        except UnifiNotFound:
            return

    async def _notify(self, options: dict) -> bool:
        names = {unit["id"]: unit.get("name") or unit["id"] for unit in options["units"]}
        pin_ids = sorted(
            booking.id
            for booking in self.store.bookings.values()
            if counts(booking) and not booking.private and not booking.pin
        )
        conflict_ids = sorted(booking.id for booking in self.store.bookings.values() if booking.conflict)
        stale_ids = sorted(unit_id for unit_id, status in self.store.units.items() if status.get("stale"))
        changed = False
        changed |= self._notify_list(
            "pin",
            pin_ids,
            "Für diese Buchungen liegt keine PIN vor: " + ", ".join(pin_ids) + ".",
        )
        rejected = sorted(self._pin_failures)
        codes = ", ".join(sorted(set(self._pin_failures.values())))
        changed |= self._notify_list(
            "pin_rejected",
            rejected,
            "UniFi hat die PIN abgelehnt (" + codes + "): " + ", ".join(rejected) + ".",
        )
        doorless = sorted(
            booking_id for booking_id in self._doorless if booking_id in self.store.bookings
        )
        changed |= self._notify_list(
            "doors",
            doorless,
            "Für diese Buchungen ist keine Tür zugeordnet, deshalb wird kein Besucher angelegt: "
            + ", ".join(doorless)
            + ".",
        )
        changed |= self._notify_list(
            "conflict",
            conflict_ids,
            "Diese Buchungen überlappen eine kombinierte Einheit. Der bisherige Stand bleibt: "
            + ", ".join(conflict_ids)
            + ".",
        )
        stale_text = []
        for unit_id in stale_ids:
            last = self.store.units[unit_id].get("last_success") or "noch keiner"
            stale_text.append(f"{names.get(unit_id, unit_id)}: letzter erfolgreicher Lauf {last}")
        changed |= self._notify_list("stale", stale_ids, "Abruf veraltet. " + " ".join(stale_text))
        return changed

    def _notify_list(self, key: str, identifiers: list[str], message: str) -> bool:
        if identifiers == self.store.notified.get(key):
            return False
        notification_id = f"{DOMAIN}_{self.entry.entry_id}_{key}"
        if identifiers:
            async_create(self.hass, message, title="beds24 Haussteuerung", notification_id=notification_id)
        else:
            async_dismiss(self.hass, notification_id)
        self.store.notified[key] = identifiers
        return True

    def _setup_notice(self, options: dict) -> None:
        missing = not options["units"]
        notification_id = f"{DOMAIN}_{self.entry.entry_id}_setup"
        if missing and not self._missing_units:
            async_create(
                self.hass,
                "Noch keine buchbare Einheit konfiguriert. Zonen, Einheiten, Türen und Kreise stehen unter Konfigurieren.",
                title="beds24 Haussteuerung",
                notification_id=notification_id,
            )
        elif not missing and self._missing_units:
            async_dismiss(self.hass, notification_id)
        self._missing_units = missing

    def _fire(self, events: list[dict], options: dict) -> None:
        names = {unit["id"]: unit.get("name") or unit["id"] for unit in options["units"]}
        for event in events:
            event_type = _EVENTS[event["type"]]
            payload = {key: value for key, value in event.items() if key != "type"}
            payload["unit"] = names.get(payload.get("unit_id"), payload.get("unit_id"))
            previous = payload.get("previous")
            if isinstance(previous, dict):
                previous["unit"] = names.get(previous.get("unit_id"), previous.get("unit_id"))
            self.hass.bus.async_fire(event_type, payload)

    def _start_reauth(self) -> None:
        if self._reauth_started:
            return
        self._reauth_started = True
        self.entry.async_start_reauth(self.hass)

    def _settings(self, options: dict) -> NormalizeSettings:
        zone = dt_util.get_default_time_zone()
        features = tuple(
            FeatureSpec(item["name"], item.get("notes_text") or "", item.get("info_code") or "")
            for item in options["features"]
            if item.get("name")
        )
        return NormalizeSettings(
            zone=zone,
            pin_code=str(options.get("info_pin") or ""),
            arrival_code=str(options.get("info_arrival") or ""),
            departure_code=str(options.get("info_departure") or ""),
            default_arrival=parse_clock(options.get("default_arrival")) or time(15, 0),
            default_departure=parse_clock(options.get("default_departure")) or time(10, 0),
            private_words=tuple(options.get("private_words") or []),
            private_case_sensitive=bool(options.get("private_case_sensitive")),
            private_code=str(options.get("private_info_code") or ""),
            include_black=bool(options.get("include_black")),
            features=features,
        )

    def public_state(self) -> dict:
        """State for entities. It never contains a PIN or a note."""

        options = self.options
        zone = dt_util.get_default_time_zone()
        now = datetime.now(zone)
        today = now.date()
        bookings = self.store.bookings

        def zones_for(unit_id: str) -> set[str]:
            for unit in options["units"]:
                if unit["id"] == unit_id:
                    return set(unit.get("zone_ids") or [])
            return set()

        units = {}
        for unit in options["units"]:
            status = self.store.units.get(unit["id"], {})
            if status.get("stale"):
                label = STALE
            elif not status.get("last_success"):
                label = UNKNOWN
            else:
                label = CURRENT
            rows = [public_fields(booking) for booking in bookings.values() if booking.unit_id == unit["id"]]
            units[unit["id"]] = {
                "name": unit.get("name") or unit["id"],
                "state": label,
                "last_success": status.get("last_success"),
                "bookings": rows,
            }
        phases = {}
        demands = {}
        for kind, circuits in (("heat", options["heating"]), ("dhw", options["dhw"])):
            for circuit in circuits:
                windows, identifiers = circuit_windows(bookings, set(circuit.get("zone_ids") or []), zones_for)
                lead = self._duration(circuit.get("lead_entity"))
                phase = phase_for(
                    now,
                    windows,
                    timedelta(0) if lead is None else lead,
                    self._forced(circuit.get("frost_entity")),
                    self._duration(circuit.get("vacancy_entity")) if circuit.get("vacancy_entity") else None,
                )
                phases[circuit["id"]] = {
                    "name": circuit.get("name") or circuit["id"],
                    "kind": kind,
                    "phase": phase,
                    "booking_ids": identifiers,
                }
                demands[circuit["id"]] = phase in (COMFORT, PREHEAT)
        generators = {}
        for generator in options["generators"]:
            linked = [
                circuit["id"]
                for circuit in options["heating"]
                if circuit.get("generator_id") == generator["id"]
            ]
            generators[generator["id"]] = {
                "name": generator.get("name") or generator["id"],
                "on": any(demands.get(circuit_id) for circuit_id in linked),
            }
        presence = {}
        for signal in options["presence"]:
            presence[signal["id"]] = {
                "name": signal.get("name") or signal["id"],
                "on": presence_on(
                    list(bookings.values()),
                    set(signal.get("zone_ids") or []),
                    today,
                    zone,
                    zones_for,
                ),
            }
        pending_ids = sorted(booking.id for booking in bookings.values() if booking.access_pending)
        pending_ids.extend(tomb.booking_id for tomb in self.store.tombstones)
        return {
            "units": units,
            "phases": phases,
            "demands": demands,
            "generators": generators,
            "presence": presence,
            "access": {
                "state": PENDING if pending_ids else CURRENT,
                "pending_ids": pending_ids,
            },
        }

    def _duration(self, entity_id: str | None) -> timedelta | None:
        if not entity_id:
            return None
        state = self.hass.states.get(entity_id)
        if state is None or state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE, ""):
            return None
        try:
            return timedelta(hours=float(state.state))
        except (TypeError, ValueError):
            return None

    def _forced(self, entity_id: str | None) -> bool:
        if not entity_id:
            return False
        state = self.hass.states.get(entity_id)
        return bool(state and state.state == "on")
