"""Phase and status sensors."""

from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .entity import device_info
from .logic import CURRENT, PENDING, PHASES, STALE, UNKNOWN


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    options = coordinator.options
    entities: list[SensorEntity] = [AccessSensor(coordinator)]
    entities.extend(UnitStatusSensor(coordinator, unit) for unit in options["units"])
    entities.extend(PhaseSensor(coordinator, circuit, "heat") for circuit in options["heating"])
    entities.extend(PhaseSensor(coordinator, circuit, "dhw") for circuit in options["dhw"])
    async_add_entities(entities)


class _Base(CoordinatorEntity, SensorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator)
        self._attr_device_info = device_info(coordinator.entry.entry_id)


class UnitStatusSensor(_Base):
    """Reports whether the unit's last read is still current."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [CURRENT, STALE, UNKNOWN]
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:calendar-sync"

    def __init__(self, coordinator, unit: dict) -> None:
        super().__init__(coordinator)
        self._unit_id = unit["id"]
        self._attr_unique_id = f"{coordinator.entry.entry_id}_status_{unit['id']}"
        self._attr_name = f"{unit.get('name') or unit['id']} Abgleich"

    @property
    def native_value(self) -> str | None:
        unit = (self.coordinator.data or {}).get("units", {}).get(self._unit_id)
        return None if unit is None else unit["state"]

    @property
    def extra_state_attributes(self) -> dict:
        unit = (self.coordinator.data or {}).get("units", {}).get(self._unit_id, {})
        return {"last_success": unit.get("last_success"), "belegungen": unit.get("bookings") or []}


class PhaseSensor(_Base):
    """Phase of a heating or domestic-hot-water circuit."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = list(PHASES)
    _attr_icon = "mdi:thermostat"

    def __init__(self, coordinator, circuit: dict, kind: str) -> None:
        super().__init__(coordinator)
        self._circuit_id = circuit["id"]
        self._attr_unique_id = f"{coordinator.entry.entry_id}_phase_{kind}_{circuit['id']}"
        self._attr_name = circuit.get("name") or circuit["id"]

    @property
    def native_value(self) -> str | None:
        phase = (self.coordinator.data or {}).get("phases", {}).get(self._circuit_id)
        return None if phase is None else phase["phase"]

    @property
    def extra_state_attributes(self) -> dict:
        phase = (self.coordinator.data or {}).get("phases", {}).get(self._circuit_id, {})
        return {"booking_ids": phase.get("booking_ids") or []}


class AccessSensor(_Base):
    """Separate from the calendar: pending means a visitor write is still open."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [CURRENT, PENDING]
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:door"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.entry.entry_id}_access"
        self._attr_name = "Zutritt"

    @property
    def native_value(self) -> str | None:
        access = (self.coordinator.data or {}).get("access")
        return None if access is None else access["state"]

    @property
    def extra_state_attributes(self) -> dict:
        access = (self.coordinator.data or {}).get("access", {})
        return {"pending_ids": access.get("pending_ids") or []}
