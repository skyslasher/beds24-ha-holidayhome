"""UniFi Access visitor client. PIN values are never put into errors or logs."""

from __future__ import annotations

from typing import Any

import aiohttp

from .logic import resources_from_access, visitor_missing


class UnifiError(Exception):
    """A visitor write did not complete."""

    def __init__(self, status: str, *, stop: bool = False) -> None:
        super().__init__(status)
        self.status = status
        self.stop = stop


class UnifiAuthError(UnifiError):
    """The controller rejected the token."""

    def __init__(self, status: str) -> None:
        super().__init__(status, stop=True)


class UnifiNotFound(UnifiError):
    """The visitor is no longer on the controller."""

    def __init__(self) -> None:
        super().__init__("404", stop=False)


class UnifiPinError(UnifiError):
    """The visitor write succeeded and the PIN was rejected."""


class UnifiClient:
    """Create, update, and remove visitors with a beds24 PIN."""

    def __init__(self, session: aiohttp.ClientSession, host: str, token: str) -> None:
        self._session = session
        self._host = host.rstrip("/")
        self._token = token

    async def async_ping(self) -> None:
        """Reach the controller. A 403 still means the token was accepted."""

        status = await self._status("GET", "/api/v1/developer/visitors?page_num=1&page_size=1")
        if status == 401:
            raise UnifiAuthError("401")
        if status in (200, 403):
            return
        if status == 0:
            raise UnifiError("connect", stop=True)
        raise UnifiError(str(status))

    async def async_list_resources(self) -> list[dict]:
        """Return doors and door groups. Needs view:space."""

        doors = await self._items("/api/v1/developer/doors")
        groups = await self._items("/api/v1/developer/door_groups")
        try:
            topology = await self._items("/api/v1/developer/door_groups/topology")
        except UnifiError as err:
            if err.status not in ("404", "403"):
                raise
            topology = []
        return resources_from_access(doors, groups, topology)

    async def _items(self, path: str) -> list[dict]:
        payload = await self._json("GET", path, None)
        data = payload.get("data")
        if data is None:
            return []
        if not isinstance(data, list):
            raise UnifiError("shape")
        return [item for item in data if isinstance(item, dict)]

    async def async_create_visitor(
        self,
        first_name: str,
        last_name: str,
        start: int,
        end: int,
        resources: list[dict],
    ) -> str:
        payload = await self._json(
            "POST",
            "/api/v1/developer/visitors",
            self._visitor_body(first_name, last_name, start, end, resources),
        )
        data = payload.get("data")
        if isinstance(data, dict) and data.get("id"):
            return str(data["id"])
        if isinstance(data, str) and data:
            return data
        raise UnifiError("id")

    async def async_update_visitor(
        self,
        visitor_id: str,
        first_name: str,
        last_name: str,
        start: int,
        end: int,
        resources: list[dict],
    ) -> None:
        await self._json(
            "PUT",
            f"/api/v1/developer/visitors/{visitor_id}",
            self._visitor_body(first_name, last_name, start, end, resources),
        )

    def _visitor_body(
        self,
        first_name: str,
        last_name: str,
        start: int,
        end: int,
        resources: list[dict],
    ) -> dict:
        body = {
            "first_name": first_name,
            "last_name": last_name,
            "start_time": start,
            "end_time": end,
            "visit_reason": "Others",
        }
        if resources:
            body["resources"] = resources
        return body

    async def async_assign_pin(self, visitor_id: str, pin: str) -> None:
        """Replace the PIN. An update of the visitor removes the previous one."""

        await self._clear_pin(visitor_id)
        try:
            await self._put_pin(visitor_id, pin)
        except UnifiPinError as err:
            if err.status != "CODE_CREDS_PIN_CODE_CREDS_ALREADY_EXIST":
                raise
            await self._clear_pin(visitor_id)
            await self._put_pin(visitor_id, pin)

    async def _put_pin(self, visitor_id: str, pin: str) -> None:
        try:
            await self._json(
                "PUT",
                f"/api/v1/developer/visitors/{visitor_id}/pin_codes",
                {"pin_code": pin},
            )
        except UnifiError as err:
            if err.stop or isinstance(err, (UnifiAuthError, UnifiNotFound)):
                raise
            raise UnifiPinError(err.status) from err

    async def _clear_pin(self, visitor_id: str) -> None:
        try:
            await self._json("DELETE", f"/api/v1/developer/visitors/{visitor_id}/pin_codes", None)
        except UnifiError as err:
            if err.stop or isinstance(err, UnifiAuthError):
                raise

    async def async_visitor_exists(self, visitor_id: str) -> bool:
        try:
            await self._json("GET", f"/api/v1/developer/visitors/{visitor_id}", None)
        except UnifiNotFound:
            return False
        return True

    async def async_delete_visitor(self, visitor_id: str) -> None:
        await self._json("DELETE", f"/api/v1/developer/visitors/{visitor_id}?is_force=true", None)

    async def _status(self, method: str, path: str) -> int:
        try:
            async with self._session.request(
                method,
                f"{self._host}{path}",
                headers=self._headers(),
                timeout=aiohttp.ClientTimeout(total=20),
            ) as response:
                await response.read()
                return response.status
        except aiohttp.ClientError:
            return 0

    async def _json(self, method: str, path: str, body: dict | None) -> dict:
        try:
            async with self._session.request(
                method,
                f"{self._host}{path}",
                headers=self._headers(),
                json=body,
                timeout=aiohttp.ClientTimeout(total=30),
            ) as response:
                status = response.status
                if status in (401, 403):
                    raise UnifiAuthError(str(status))
                try:
                    payload: Any = await response.json(content_type=None)
                except (aiohttp.ContentTypeError, ValueError) as err:
                    if status == 404:
                        raise UnifiNotFound() from err
                    raise UnifiError(str(status) if status else "json") from err
        except aiohttp.ClientError as err:
            raise UnifiError("connect", stop=True) from err
        code = payload.get("code") if isinstance(payload, dict) else None
        if status == 404 or visitor_missing(code):
            raise UnifiNotFound()
        if status >= 400:
            raise UnifiError(str(code).split()[0] if code else str(status))
        if isinstance(payload, dict) and not _accepted(code):
            raise UnifiError(str(code or "code").split()[0])
        if not isinstance(payload, dict):
            raise UnifiError("shape")
        return payload

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._token}",
            "accept": "application/json",
            "content-type": "application/json",
        }


def _accepted(code: object) -> bool:
    if code is None or code in (0, 1, "0", "1"):
        return True
    return str(code).strip().casefold() in {"success", "code_success"}
