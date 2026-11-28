"""Volvo entity-basklasser.

Till skillnad från den inbyggda integrationen (en bil per konfigurationspost) hanterar SMGD-varianten
flera bilar i samma post. Varje entitet binds därför till en specifik bil via dess ``VehicleRuntime``.
"""

from abc import abstractmethod
from dataclasses import dataclass
from typing import override

from volvocarsapi.models import VolvoCarsApiBaseModel

from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity, EntityDescription
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER
from .coordinator import VehicleRuntime, VolvoBaseCoordinator


def get_unique_id(vin: str, key: str) -> str:
    """Entitetens unika id."""
    return f"{vin}_{key}".lower()


def value_to_translation_key(value: str) -> str:
    """Se till att översättningsnyckeln är giltig."""
    return value.lower()


@dataclass(frozen=True, kw_only=True)
class VolvoEntityDescription(EntityDescription):
    """Beskriver en Volvo-entitet."""

    api_field: str | None = None


class VolvoBaseEntity(Entity):
    """Gemensam bas – en entitet som hör till en specifik bil."""

    _attr_has_entity_name = True

    def __init__(
        self,
        runtime: VehicleRuntime,
        description: VolvoEntityDescription,
    ) -> None:
        """Initiera entiteten för en given bil."""
        self.entity_description: VolvoEntityDescription = description
        self.runtime = runtime

        if description.device_class != SensorDeviceClass.BATTERY:
            self._attr_translation_key = description.key

        vehicle = runtime.context.vehicle
        self._attr_unique_id = get_unique_id(vehicle.vin, description.key)

        model = (
            f"{vehicle.description.model} ({vehicle.model_year})"
            if vehicle.fuel_type == "NONE"
            else f"{vehicle.description.model}"
            f" {vehicle.fuel_type} ({vehicle.model_year})"
        )

        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, vehicle.vin)},
            manufacturer=MANUFACTURER,
            model=model,
            model_id=f"{vehicle.description.model} ({vehicle.model_year})",
            name=f"{MANUFACTURER} {vehicle.description.model}",
            serial_number=vehicle.vin,
        )

    @property
    def vin(self) -> str:
        """Bilens VIN."""
        return self.runtime.context.vehicle.vin


class VolvoEntity(CoordinatorEntity[VolvoBaseCoordinator], VolvoBaseEntity):
    """Volvo-entitet som följer en koordinator."""

    def __init__(
        self,
        coordinator: VolvoBaseCoordinator,
        description: VolvoEntityDescription,
    ) -> None:
        """Initiera entiteten."""
        CoordinatorEntity.__init__(self, coordinator)
        VolvoBaseEntity.__init__(self, coordinator.vehicle_runtime, description)

        self._update_state(coordinator.get_api_field(description.api_field))

    @callback
    @override
    def _handle_coordinator_update(self) -> None:
        """Hantera ny data från koordinatorn."""
        api_field = self.coordinator.get_api_field(self.entity_description.api_field)
        self._update_state(api_field)
        super()._handle_coordinator_update()

    @property
    @override
    def available(self) -> bool:
        """Om entiteten är tillgänglig."""
        if self.entity_description.api_field:
            api_field = self.coordinator.get_api_field(
                self.entity_description.api_field
            )
            return super().available and api_field is not None

        return super().available

    @abstractmethod
    def _update_state(self, api_field: VolvoCarsApiBaseModel | None) -> None:
        """Uppdatera entitetens tillstånd."""
