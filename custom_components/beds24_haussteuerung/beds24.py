"""beds24 API V2 client. Responses are not logged: they contain PINs and notes."""

from __future__ import annotations

from typing import Any

import aiohttp

from .logic import PageError, parse_booking_page, rooms_from_properties

API_ROOT = "https://beds24.com/api/v2"
PAGE_LIMIT = 50


class Beds24Error(Exception):
    """The read cannot be used."""

    def __init__(self, status: str) -> None:
        super().__init__(status)
        self.status = status


class Beds24AuthError(Beds24Error):
    """The token was rejected."""


class Beds24ResponseError(Beds24Error):
    """The response was not a complete booking list."""


class Beds24Client:
    """Read bookings for one room at a time."""

    def __init__(self, session: aiohttp.ClientSession, token: str) -> None:
        self._session = session
        self._token = token

    async def async_ping(self, day: str) -> None:
        """Prove the token with a single small page."""

        await self._collect(None, day, day, ("confirmed",), page_limit=1)

    async def async_list_rooms(self) -> list[dict]:
        """Return every room with its beds24 name. Needs read:properties."""

        rooms: list[dict] = []
        seen: set[str] = set()
        page = 1
        while page <= PAGE_LIMIT:
            payload = await self._get("/properties", [("includeAllRooms", "true"), ("page", str(page))])
            try:
                batch = rooms_from_properties(payload)
                _data, more = parse_booking_page(payload)
            except PageError as err:
                raise Beds24ResponseError("page") from err
            for room in batch:
                if room["id"] in seen:
                    continue
                seen.add(room["id"])
                rooms.append(room)
            if not more:
                return rooms
            page += 1
        raise Beds24ResponseError("pages")

    async def async_fetch_room(
        self,
        room_id: str,
        departure_from: str,
        arrival_to: str,
        *,
        include_black: bool = False,
    ) -> list[dict]:
        """Return every page for one room, including cancelled bookings."""

        statuses = ("confirmed", "new", "cancelled") + (("black",) if include_black else ())
        try:
            return await self._collect(
                room_id,
                departure_from,
                arrival_to,
                statuses,
            )
        except Beds24ResponseError as err:
            if err.status != "400":
                raise
        merged: dict[str, dict] = {}
        for status in statuses:
            for row in await self._collect(room_id, departure_from, arrival_to, (status,)):
                merged[str(row["id"])] = row
        return list(merged.values())

    async def _collect(
        self,
        room_id: str | None,
        departure_from: str,
        arrival_to: str,
        statuses: tuple[str, ...],
        page_limit: int = PAGE_LIMIT,
    ) -> list[dict]:
        rows: list[dict] = []
        page = 1
        while page <= page_limit:
            batch, more = await self._page(room_id, departure_from, arrival_to, statuses, page)
            rows.extend(batch)
            if not more or page_limit == 1:
                return rows
            page += 1
        raise Beds24ResponseError("pages")

    async def _page(
        self,
        room_id: str | None,
        departure_from: str,
        arrival_to: str,
        statuses: tuple[str, ...],
        page: int,
    ) -> tuple[list[dict], bool]:
        params: list[tuple[str, str]] = [
            ("includeInfoItems", "true"),
            ("departureFrom", departure_from),
            ("arrivalTo", arrival_to),
            ("page", str(page)),
        ]
        if room_id is not None:
            params.append(("roomId", str(room_id)))
        params.extend(("status", status) for status in statuses)
        try:
            return parse_booking_page(await self._get("/bookings", params))
        except PageError as err:
            raise Beds24ResponseError("page") from err

    async def _get(self, path: str, params: list[tuple[str, str]]) -> Any:
        try:
            async with self._session.get(
                f"{API_ROOT}{path}",
                headers={"token": self._token, "accept": "application/json"},
                params=params,
                timeout=aiohttp.ClientTimeout(total=45),
            ) as response:
                status_code = response.status
                if status_code in (401, 403):
                    raise Beds24AuthError(str(status_code))
                if status_code != 200:
                    raise Beds24ResponseError(str(status_code))
                try:
                    return await response.json(content_type=None)
                except (aiohttp.ContentTypeError, ValueError) as err:
                    raise Beds24ResponseError("json") from err
        except aiohttp.ClientError as err:
            raise Beds24ResponseError("connect") from err
