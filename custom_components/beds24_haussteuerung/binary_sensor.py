"""Heat demand, generator request, and presence."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .entity import device_info


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    options = coordinator.options
    entities: list[BinarySensorEntity] = []
    entities.extend(DemandSensor(coordinator, circuit, "heat") for circuit in options["heating"])
    entities.extend(DemandSensor(coordinator, circuit, "dhw") for circuit in options["dhw"])
    entities.extend(GeneratorSensor(coordinator, generator) for generator in options["generators"])
    entities.extend(PresenceSensor(coordinator, signal) for signal in options["presence"])
    async_add_entities(entities)


class _Base(CoordinatorEntity, BinarySensorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator)
        self._attr_device_info = device_info(coordinator.entry.entry_id)


class DemandSensor(_Base):
    """On while the circuit is in comfort or preheat."""

    _attr_device_class = BinarySensorDeviceClass.HEAT

    def __init__(self, coordinator, circuit: dict, kind: str) -> None:
        super().__init__(coordinator)
        self._circuit_id = circuit["id"]
        self._attr_unique_id = f"{coordinator.entry.entry_id}_demand_{kind}_{circuit['id']}"
        self._attr_name = f"{circuit.get('name') or circuit['id']} Anforderung"

    @property
    def is_on(self) -> bool | None:
        demands = (self.coordinator.data or {}).get("demands")
        if demands is None or self._circuit_id not in demands:
            return None
        return bool(demands[self._circuit_id])


class GeneratorSensor(_Base):
    """On while any linked heating circuit requests heat."""

    _attr_device_class = BinarySensorDeviceClass.HEAT

    def __init__(self, coordinator, generator: dict) -> None:
        super().__init__(coordinator)
        self._generator_id = generator["id"]
        self._attr_unique_id = f"{coordinator.entry.entry_id}_generator_{generator['id']}"
        self._attr_name = f"{generator.get('name') or generator['id']} angefordert"

    @property
    def is_on(self) -> bool | None:
        generators = (self.coordinator.data or {}).get("generators")
        if generators is None or self._generator_id not in generators:
            return None
        return bool(generators[self._generator_id]["on"])


class PresenceSensor(_Base):
    """On from the arrival day through the departure day, both included."""

    _attr_device_class = BinarySensorDeviceClass.OCCUPANCY

    def __init__(self, coordinator, signal: dict) -> None:
        super().__init__(coordinator)
        self._signal_id = signal["id"]
        self._attr_unique_id = f"{coordinator.entry.entry_id}_presence_{signal['id']}"
        self._attr_name = signal.get("name") or signal["id"]

    @property
    def is_on(self) -> bool | None:
        presence = (self.coordinator.data or {}).get("presence")
        if presence is None or self._signal_id not in presence:
            return None
        return bool(presence[self._signal_id]["on"])
