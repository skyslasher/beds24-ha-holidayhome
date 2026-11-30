"""Config and options flow for zones, units, doors, and circuits."""

from __future__ import annotations

import uuid
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers import selector
from homeassistant.util import dt as dt_util

from .beds24 import Beds24AuthError, Beds24Client, Beds24Error
from .const import DOMAIN, normalize_options
from .logic import parse_clock
from .unifi import UnifiAuthError, UnifiClient, UnifiError

_ACTION = selector.SelectSelector(
    selector.SelectSelectorConfig(
        options=[
            {"value": "add", "label": "Hinzufügen"},
            {"value": "edit", "label": "Bearbeiten"},
            {"value": "remove", "label": "Entfernen"},
            {"value": "back", "label": "Zurück"},
        ],
        mode=selector.SelectSelectorMode.DROPDOWN,
    )
)


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


def _text(kind: selector.TextSelectorType = selector.TextSelectorType.TEXT) -> selector.TextSelector:
    return selector.TextSelector(selector.TextSelectorConfig(type=kind))


def _number(minimum: int, maximum: int) -> selector.NumberSelector:
    return selector.NumberSelector(
        selector.NumberSelectorConfig(min=minimum, max=maximum, mode=selector.NumberSelectorMode.BOX, step=1)
    )


def _zones(options: list[dict]) -> selector.SelectSelector:
    return selector.SelectSelector(
        selector.SelectSelectorConfig(
            options=[{"value": item["id"], "label": item["name"]} for item in options],
            multiple=True,
            mode=selector.SelectSelectorMode.DROPDOWN,
        )
    )


def _single(options: list[dict], extra: list[dict] | None = None) -> selector.SelectSelector:
    rows = list(extra or []) + [{"value": item["id"], "label": item.get("name") or item["id"]} for item in options]
    return selector.SelectSelector(
        selector.SelectSelectorConfig(options=rows, mode=selector.SelectSelectorMode.DROPDOWN)
    )


def _entity(domains: list[str]) -> selector.EntitySelector:
    return selector.EntitySelector(selector.EntitySelectorConfig(domain=domains))


def _resource_value(kind: str, resource_id: str) -> str:
    return f"{kind}:{resource_id}" if resource_id else ""


def _split_resource(value: str) -> tuple[str, str]:
    kind, separator, resource_id = str(value).partition(":")
    if separator and kind in ("door", "door_group") and resource_id:
        return kind, resource_id
    return "", ""


def _resource_selector(
    resources: list[dict],
    current_type: str,
    current_id: str,
    door_label: str,
    group_label: str,
) -> selector.SelectSelector:
    options = []
    known: set[str] = set()
    ordered = sorted(resources, key=lambda item: (item["type"] != "door", item["label"].casefold(), item["id"]))
    for item in ordered:
        value = _resource_value(item["type"], item["id"])
        prefix = group_label if item["type"] == "door_group" else door_label
        options.append({"value": value, "label": f"{prefix}: {item['label']}"})
        known.add(value)
    current = _resource_value(current_type, current_id)
    if current and current not in known:
        options.append({"value": current, "label": current_id})
    return selector.SelectSelector(
        selector.SelectSelectorConfig(options=options, mode=selector.SelectSelectorMode.DROPDOWN)
    )


def _room_selector(rooms: list[dict], current: str) -> selector.SelectSelector:
    options = []
    known: set[str] = set()
    ordered = sorted(rooms, key=lambda item: (item["property"].casefold(), item["name"].casefold(), item["id"]))
    for room in ordered:
        label = f"{room['property']}: {room['name']}" if room["property"] else room["name"]
        options.append({"value": room["id"], "label": label})
        known.add(room["id"])
    if current and current not in known:
        options.append({"value": current, "label": current})
    return selector.SelectSelector(
        selector.SelectSelectorConfig(options=options, mode=selector.SelectSelectorMode.DROPDOWN)
    )


class Beds24ConfigFlow(ConfigFlow, domain=DOMAIN):
    """Connect beds24 and UniFi, then store the timing defaults."""

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return Beds24OptionsFlow()

    async def async_step_user(self, user_input: dict | None = None):
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        errors: dict[str, str] = {}
        if user_input is not None:
            host = str(user_input["unifi_host"]).strip().rstrip("/")
            if not host.startswith("https://"):
                errors["unifi_host"] = "invalid_host"
            else:
                data = {
                    "beds24_token": str(user_input["beds24_token"]).strip(),
                    "unifi_host": host,
                    "unifi_token": str(user_input["unifi_token"]).strip(),
                    "unifi_verify_ssl": bool(user_input["unifi_verify_ssl"]),
                }
                errors["base"] = await self._async_test(data) or ""
                if not errors["base"]:
                    self._data = data
                    return await self.async_step_times()
                errors = {key: value for key, value in errors.items() if value}
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required("beds24_token"): _text(selector.TextSelectorType.PASSWORD),
                    vol.Required("unifi_host"): _text(selector.TextSelectorType.URL),
                    vol.Required("unifi_token"): _text(selector.TextSelectorType.PASSWORD),
                    vol.Required("unifi_verify_ssl", default=False): selector.BooleanSelector(),
                }
            ),
            errors=errors,
        )

    async def async_step_reconfigure(self, user_input: dict | None = None):
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            host = str(user_input["unifi_host"]).strip().rstrip("/")
            if not host.startswith("https://"):
                errors["unifi_host"] = "invalid_host"
            else:
                beds24 = str(user_input.get("beds24_token") or "").strip() or str(entry.data["beds24_token"])
                unifi = str(user_input.get("unifi_token") or "").strip() or str(entry.data["unifi_token"])
                data = {
                    **entry.data,
                    "beds24_token": beds24,
                    "unifi_host": host,
                    "unifi_token": unifi,
                    "unifi_verify_ssl": bool(user_input["unifi_verify_ssl"]),
                }
                error = await self._async_test(data)
                if error:
                    errors["base"] = error
                else:
                    self.hass.config_entries.async_update_entry(entry, data=data)
                    return self.async_abort(reason="reconfigure_successful")
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(
                    {
                        vol.Optional("beds24_token", default=""): _text(selector.TextSelectorType.PASSWORD),
                        vol.Required("unifi_host"): _text(selector.TextSelectorType.URL),
                        vol.Optional("unifi_token", default=""): _text(selector.TextSelectorType.PASSWORD),
                        vol.Required("unifi_verify_ssl"): selector.BooleanSelector(),
                    }
                ),
                {
                    "unifi_host": entry.data.get("unifi_host", ""),
                    "unifi_verify_ssl": bool(entry.data.get("unifi_verify_ssl")),
                },
            ),
            errors=errors,
        )

    async def async_step_reauth(self, entry_data: dict):
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict | None = None):
        errors: dict[str, str] = {}
        entry = self.hass.config_entries.async_get_entry(self.context["entry_id"])
        assert entry is not None
        if user_input is not None:
            data = {
                **entry.data,
                "beds24_token": str(user_input["beds24_token"]).strip(),
                "unifi_token": str(user_input["unifi_token"]).strip(),
            }
            error = await self._async_test(data)
            if error:
                errors["base"] = error
            else:
                self.hass.config_entries.async_update_entry(entry, data=data)
                return self.async_abort(reason="reauth_successful")
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema(
                {
                    vol.Required("beds24_token"): _text(selector.TextSelectorType.PASSWORD),
                    vol.Required("unifi_token"): _text(selector.TextSelectorType.PASSWORD),
                }
            ),
            errors=errors,
        )

    async def async_step_times(self, user_input: dict | None = None):
        errors: dict[str, str] = {}
        if user_input is not None:
            if parse_clock(user_input["default_arrival"]) is None or parse_clock(user_input["default_departure"]) is None:
                errors["base"] = "invalid_time"
            else:
                options = normalize_options(_absorb_time_fields(user_input, self.hass.config.language))
                return self.async_create_entry(title="beds24 Haussteuerung", data=self._data, options=options)
        return self.async_show_form(
            step_id="times",
            data_schema=_times_schema(language=self.hass.config.language),
            errors=errors,
        )

    async def _async_test(self, data: dict) -> str | None:
        day = dt_util.now().date().isoformat()
        beds = Beds24Client(async_get_clientsession(self.hass), data["beds24_token"])
        unifi = UnifiClient(
            async_get_clientsession(self.hass, verify_ssl=bool(data["unifi_verify_ssl"])),
            data["unifi_host"],
            data["unifi_token"],
        )
        try:
            await beds.async_ping(day)
        except Beds24AuthError:
            return "invalid_auth"
        except Beds24Error:
            return "cannot_connect"
        try:
            await unifi.async_ping()
        except UnifiAuthError:
            return "invalid_auth_unifi"
        except UnifiError:
            return "cannot_connect_unifi"
        return None


_TIME_LABELS = {
    "de": {
        "private_words": "Prüfworte in der Notiz",
        "private_case_sensitive": "Groß- und Kleinschreibung beachten",
        "include_black": "Blindbuchungen wie bestätigte Buchungen behandeln",
    },
    "en": {
        "private_words": "Private-use words in the notes",
        "private_case_sensitive": "Match case",
        "include_black": "Treat black bookings as confirmed",
    },
}


def _time_labels(language: str) -> dict[str, str]:
    return _TIME_LABELS["de"] if str(language).startswith("de") else _TIME_LABELS["en"]


def _absorb_time_fields(user_input: dict, language: str) -> dict:
    """Store the visible field names under the internal option keys."""

    mapped = dict(user_input)
    for internal, label in _time_labels(language).items():
        if label in mapped:
            mapped[internal] = mapped.pop(label)
    return mapped


def _word_list(words: list[str]) -> selector.SelectSelector:
    """A list the user extends by typing another word."""

    return selector.SelectSelector(
        selector.SelectSelectorConfig(
            options=[{"value": word, "label": word} for word in words],
            multiple=True,
            custom_value=True,
            mode=selector.SelectSelectorMode.DROPDOWN,
        )
    )


def _times_schema(current: dict | None = None, language: str = "de") -> vol.Schema:
    current = normalize_options(current)
    labels = _time_labels(language)
    return vol.Schema(
        {
            vol.Required("scan_interval_minutes", default=current["scan_interval_minutes"]): _number(1, 1440),
            vol.Required("window_past_days", default=current["window_past_days"]): _number(0, 30),
            vol.Required("window_future_months", default=current["window_future_months"]): _number(1, 36),
            vol.Required("deletion_threshold", default=current["deletion_threshold"]): _number(0, 100),
            vol.Required("retention_days", default=current["retention_days"]): _number(1, 3650),
            vol.Required("default_arrival", default=current["default_arrival"]): str,
            vol.Required("default_departure", default=current["default_departure"]): str,
            vol.Optional("info_pin", default=current["info_pin"]): str,
            vol.Optional("info_arrival", default=current["info_arrival"]): str,
            vol.Optional("info_departure", default=current["info_departure"]): str,
            vol.Optional(labels["private_words"], default=current["private_words"]): _word_list(
                current["private_words"]
            ),
            vol.Optional(
                labels["private_case_sensitive"], default=current["private_case_sensitive"]
            ): selector.BooleanSelector(),
            vol.Optional("private_info_code", default=current["private_info_code"]): str,
            vol.Optional(labels["include_black"], default=current["include_black"]): selector.BooleanSelector(),
        }
    )


class Beds24OptionsFlow(OptionsFlow):
    """Edit the configurable model after setup."""

    def __init__(self) -> None:
        self._draft: dict | None = None
        self._edit_id: str | None = None

    def _options(self) -> dict:
        if self._draft is None:
            self._draft = normalize_options(self.config_entry.options)
        return self._draft

    async def async_step_init(self, user_input: dict | None = None):
        return self.async_show_menu(
            step_id="init",
            menu_options=[
                "times",
                "zones",
                "units",
                "doors",
                "generators",
                "heating",
                "dhw",
                "presence",
                "features",
                "save",
            ],
        )

    async def async_step_save(self, user_input: dict | None = None):
        return self.async_create_entry(title="", data=self._options())

    async def async_step_times(self, user_input: dict | None = None):
        errors: dict[str, str] = {}
        if user_input is not None:
            if parse_clock(user_input["default_arrival"]) is None or parse_clock(user_input["default_departure"]) is None:
                errors["base"] = "invalid_time"
            else:
                self._options().update(_absorb_time_fields(user_input, self.hass.config.language))
                self._persist()
                return await self.async_step_init()
        return self.async_show_form(
            step_id="times",
            data_schema=_times_schema(self._options(), self.hass.config.language),
            errors=errors,
        )

    async def async_step_zones(self, user_input: dict | None = None):
        return await self._list("zones", "zone_edit", user_input)

    async def async_step_units(self, user_input: dict | None = None):
        return await self._list("units", "unit_edit", user_input)

    async def async_step_doors(self, user_input: dict | None = None):
        return await self._list("doors", "door_edit", user_input)

    async def async_step_generators(self, user_input: dict | None = None):
        return await self._list("generators", "generator_edit", user_input)

    async def async_step_heating(self, user_input: dict | None = None):
        return await self._list("heating", "heating_edit", user_input)

    async def async_step_dhw(self, user_input: dict | None = None):
        return await self._list("dhw", "dhw_edit", user_input)

    async def async_step_presence(self, user_input: dict | None = None):
        return await self._list("presence", "presence_edit", user_input)

    async def async_step_features(self, user_input: dict | None = None):
        return await self._list("features", "feature_edit", user_input)

    async def _list(self, key: str, edit_step: str, user_input: dict | None):
        errors: dict[str, str] = {}
        items = self._options()[key]
        if user_input is not None:
            action = user_input["action"]
            selected = user_input.get("item") or None
            if action == "back":
                return await self.async_step_init()
            needs_zone = key in ("units", "doors", "heating", "dhw", "presence")
            if action == "add" and needs_zone and not self._options()["zones"]:
                errors["base"] = "zone"
            elif action == "add":
                self._edit_id = None
                return await getattr(self, f"async_step_{edit_step}")()
            if action in ("edit", "remove") and not selected:
                errors["base"] = "select"
            elif action == "remove":
                error = self._remove(key, selected)
                if error:
                    errors["base"] = error
                else:
                    self._persist()
            elif action == "edit":
                self._edit_id = selected
                return await getattr(self, f"async_step_{edit_step}")()
        schema: dict[Any, Any] = {vol.Required("action", default="add"): _ACTION}
        if items:
            schema[vol.Optional("item")] = _single(items)
        return self.async_show_form(step_id=key, data_schema=vol.Schema(schema), errors=errors)

    def _remove(self, key: str, item_id: str) -> str | None:
        if key == "zones" and self._zone_used(item_id):
            return "in_use"
        if key == "generators" and any(item.get("generator_id") == item_id for item in self._options()["heating"]):
            return "in_use"
        self._options()[key] = [item for item in self._options()[key] if item["id"] != item_id]
        return None

    def _zone_used(self, zone_id: str) -> bool:
        options = self._options()
        for key in ("units", "doors", "heating", "dhw", "presence"):
            for item in options[key]:
                if zone_id in (item.get("zone_ids") or []):
                    return True
        return False

    def _current(self, key: str) -> dict:
        if not self._edit_id:
            return {}
        return next((item for item in self._options()[key] if item["id"] == self._edit_id), {})

    def _save(self, key: str, item: dict):
        items = [existing for existing in self._options()[key] if existing["id"] != item["id"]]
        items.append(item)
        self._options()[key] = items
        self._edit_id = None
        self._persist()

    def _persist(self) -> None:
        self.hass.config_entries.async_update_entry(
            self.config_entry,
            options=normalize_options(self._options()),
        )

    async def async_step_zone_edit(self, user_input: dict | None = None):
        errors: dict[str, str] = {}
        if user_input is not None:
            name = str(user_input["name"]).strip()
            if not name:
                errors["name"] = "name"
            else:
                current = self._current("zones")
                self._save("zones", {"id": current.get("id") or _new_id(), "name": name})
                return await self.async_step_zones()
        return self.async_show_form(
            step_id="zone_edit",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema({vol.Required("name"): str}),
                self._current("zones"),
            ),
            errors=errors,
        )

    async def _async_rooms(self) -> tuple[list[dict], str | None]:
        client = Beds24Client(async_get_clientsession(self.hass), self.config_entry.data["beds24_token"])
        try:
            rooms = await client.async_list_rooms()
        except Beds24AuthError:
            return [], "properties"
        except Beds24Error:
            return [], "cannot_connect"
        if not rooms:
            return [], "rooms"
        return rooms, None

    async def async_step_unit_edit(self, user_input: dict | None = None):
        errors: dict[str, str] = {}
        rooms, room_error = await self._async_rooms()
        by_id = {room["id"]: room for room in rooms}
        if user_input is not None:
            name = str(user_input["name"]).strip()
            room_id = str(user_input["room_id"]).strip()
            zones = list(user_input.get("zones") or [])
            room = by_id.get(room_id)
            if not name and room:
                name = room["name"]
            duplicate = any(
                str(item.get("room_id")) == room_id and item["id"] != (self._edit_id or "")
                for item in self._options()["units"]
            )
            if not name:
                errors["name"] = "name"
            elif not room_id:
                errors["room_id"] = "name"
            elif not zones:
                errors["zones"] = "zone"
            elif duplicate:
                errors["room_id"] = "duplicate"
            else:
                current = self._current("units")
                self._save(
                    "units",
                    {"id": current.get("id") or _new_id(), "name": name, "room_id": room_id, "zone_ids": zones},
                )
                return await self.async_step_units()
        if room_error and "base" not in errors:
            errors["base"] = room_error
        current = self._current("units")
        room_id = str(current.get("room_id") or "")
        room_field = _room_selector(rooms, room_id) if rooms else str
        return self.async_show_form(
            step_id="unit_edit",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(
                    {
                        vol.Required("name"): str,
                        vol.Required("room_id"): room_field,
                        vol.Required("zones"): _zones(self._options()["zones"]),
                    }
                ),
                {**current, "zones": current.get("zone_ids") or []},
            ),
            errors=errors,
        )

    async def _async_resources(self) -> tuple[list[dict], str | None]:
        data = self.config_entry.data
        client = UnifiClient(
            async_get_clientsession(self.hass, verify_ssl=bool(data.get("unifi_verify_ssl"))),
            str(data["unifi_host"]),
            str(data["unifi_token"]),
        )
        try:
            resources = await client.async_list_resources()
        except UnifiAuthError as err:
            return [], "spaces" if err.status == "403" else "unifi_auth"
        except UnifiError:
            return [], "unifi_connect"
        if not resources:
            return [], "doors"
        return resources, None

    async def async_step_door_edit(self, user_input: dict | None = None):
        errors: dict[str, str] = {}
        resources, resource_error = await self._async_resources()
        by_value = {_resource_value(item["type"], item["id"]): item for item in resources}
        if user_input is not None:
            name = str(user_input["name"]).strip()
            zones = list(user_input.get("zones") or [])
            if resources:
                resource_type, resource_id = _split_resource(str(user_input.get("resource") or ""))
            else:
                resource_type = str(user_input.get("resource_type") or "")
                resource_id = str(user_input.get("resource_id") or "").strip()
            chosen = by_value.get(_resource_value(resource_type, resource_id))
            if not name and chosen:
                name = chosen["name"]
            duplicate = any(
                str(item.get("resource_id")) == resource_id
                and str(item.get("resource_type")) == resource_type
                and item["id"] != (self._edit_id or "")
                for item in self._options()["doors"]
            )
            if not name or not resource_id or resource_type not in ("door", "door_group"):
                errors["base"] = "name"
            elif not zones:
                errors["zones"] = "zone"
            elif duplicate:
                errors["base"] = "duplicate_door"
            else:
                current = self._current("doors")
                self._save(
                    "doors",
                    {
                        "id": current.get("id") or _new_id(),
                        "name": name,
                        "resource_id": resource_id,
                        "resource_type": resource_type,
                        "zone_ids": zones,
                    },
                )
                return await self.async_step_doors()
        if resource_error and "base" not in errors:
            errors["base"] = resource_error
        current = self._current("doors")
        german = str(self.hass.config.language).startswith("de")
        fields: dict[Any, Any] = {vol.Required("name"): str}
        suggested = {**current, "zones": current.get("zone_ids") or []}
        if resources:
            fields[vol.Required("resource")] = _resource_selector(
                resources,
                str(current.get("resource_type") or ""),
                str(current.get("resource_id") or ""),
                "Tür" if german else "Door",
                "Türgruppe" if german else "Door group",
            )
            if current.get("resource_id"):
                suggested["resource"] = _resource_value(
                    str(current.get("resource_type") or ""),
                    str(current.get("resource_id") or ""),
                )
        else:
            fields[vol.Required("resource_id")] = str
            fields[vol.Required("resource_type", default="door")] = selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=[
                        {"value": "door", "label": "Tür" if german else "Door"},
                        {"value": "door_group", "label": "Türgruppe" if german else "Door group"},
                    ]
                )
            )
        fields[vol.Required("zones")] = _zones(self._options()["zones"])
        return self.async_show_form(
            step_id="door_edit",
            data_schema=self.add_suggested_values_to_schema(vol.Schema(fields), suggested),
            errors=errors,
        )

    async def async_step_generator_edit(self, user_input: dict | None = None):
        errors: dict[str, str] = {}
        if user_input is not None:
            name = str(user_input["name"]).strip()
            if not name:
                errors["name"] = "name"
            else:
                current = self._current("generators")
                self._save("generators", {"id": current.get("id") or _new_id(), "name": name})
                return await self.async_step_generators()
        return self.async_show_form(
            step_id="generator_edit",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema({vol.Required("name"): str}),
                self._current("generators"),
            ),
            errors=errors,
        )

    async def async_step_heating_edit(self, user_input: dict | None = None):
        return await self._circuit("heating", user_input, with_generator=True)

    async def async_step_dhw_edit(self, user_input: dict | None = None):
        return await self._circuit("dhw", user_input, with_generator=False)

    async def _circuit(self, key: str, user_input: dict | None, with_generator: bool):
        errors: dict[str, str] = {}
        if user_input is not None:
            name = str(user_input["name"]).strip()
            zones = list(user_input.get("zones") or [])
            if not name:
                errors["name"] = "name"
            elif not zones:
                errors["zones"] = "zone"
            elif not user_input.get("lead_entity"):
                errors["lead_entity"] = "name"
            else:
                current = self._current(key)
                item = {
                    "id": current.get("id") or _new_id(),
                    "name": name,
                    "zone_ids": zones,
                    "lead_entity": user_input["lead_entity"],
                    "frost_entity": user_input.get("frost_entity") or "",
                    "vacancy_entity": user_input.get("vacancy_entity") or "",
                }
                if with_generator:
                    generator_id = user_input.get("generator_id") or ""
                    item["generator_id"] = "" if generator_id == "none" else generator_id
                self._save(key, item)
                return await getattr(self, f"async_step_{key}")()
        fields: dict[Any, Any] = {vol.Required("name"): str}
        if with_generator:
            fields[vol.Required("generator_id", default="none")] = _single(
                self._options()["generators"],
                [{"value": "none", "label": "Keiner"}],
            )
        fields[vol.Required("zones")] = _zones(self._options()["zones"])
        fields[vol.Required("lead_entity")] = _entity(["input_number", "number", "sensor"])
        fields[vol.Optional("frost_entity")] = _entity(["input_boolean", "switch", "binary_sensor"])
        fields[vol.Optional("vacancy_entity")] = _entity(["input_number", "number", "sensor"])
        current = self._current(key)
        suggested = {**current, "zones": current.get("zone_ids") or []}
        if with_generator:
            suggested["generator_id"] = current.get("generator_id") or "none"
        return self.async_show_form(
            step_id=f"{key}_edit",
            data_schema=self.add_suggested_values_to_schema(vol.Schema(fields), suggested),
            errors=errors,
        )

    async def async_step_presence_edit(self, user_input: dict | None = None):
        errors: dict[str, str] = {}
        if user_input is not None:
            name = str(user_input["name"]).strip()
            zones = list(user_input.get("zones") or [])
            if not name:
                errors["name"] = "name"
            elif not zones:
                errors["zones"] = "zone"
            else:
                current = self._current("presence")
                self._save(
                    "presence",
                    {"id": current.get("id") or _new_id(), "name": name, "zone_ids": zones},
                )
                return await self.async_step_presence()
        return self.async_show_form(
            step_id="presence_edit",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema({vol.Required("name"): str, vol.Required("zones"): _zones(self._options()["zones"])}),
                {**self._current("presence"), "zones": self._current("presence").get("zone_ids") or []},
            ),
            errors=errors,
        )

    async def async_step_feature_edit(self, user_input: dict | None = None):
        errors: dict[str, str] = {}
        if user_input is not None:
            name = str(user_input["name"]).strip()
            notes = str(user_input.get("notes_text") or "").strip()
            code = str(user_input.get("info_code") or "").strip()
            if not name:
                errors["name"] = "name"
            elif not notes and not code:
                errors["base"] = "name"
            else:
                current = self._current("features")
                self._save(
                    "features",
                    {"id": current.get("id") or _new_id(), "name": name, "notes_text": notes, "info_code": code},
                )
                return await self.async_step_features()
        return self.async_show_form(
            step_id="feature_edit",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(
                    {
                        vol.Required("name"): str,
                        vol.Optional("notes_text", default=""): str,
                        vol.Optional("info_code", default=""): str,
                    }
                ),
                self._current("features"),
            ),
            errors=errors,
        )
