"""Hämtning av bildata.

Bygger på den inbyggda Volvo-integrationens koordinatorer (Apache-2.0, home-assistant/core), med
skillnaderna:

* en uppsättning koordinatorer per bil, alla på samma konto och token,
* intervallen glesas ut automatiskt när flera bilar delar samma Volvo-app (dagskvoten),
* bara ``ReauthRequired`` (Volvo avvisade behörigheten) ger ny inloggning – 401/403 på enskilda
  ändpunkter och tillfälliga fel gör det aldrig.
"""

from __future__ import annotations

from abc import abstractmethod
import asyncio
from collections.abc import Callable, Coroutine
from dataclasses import dataclass, field
from datetime import timedelta
import logging
from typing import TYPE_CHECKING, Any, cast, override

from volvocarsapi.models import (
    VolvoApiException,
    VolvoAuthException,
    VolvoCarsApiBaseModel,
    VolvoCarsValue,
    VolvoCarsValueStatusField,
    VolvoCarsVehicle,
)

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import SmgdVolvoApi
from .auth import ReauthRequired, TokenManager
from .const import DAILY_CALL_BUDGET, DATA_BATTERY_CAPACITY, DOMAIN

if TYPE_CHECKING:
    from .switch import TimedCommandSwitch

VERY_SLOW_INTERVAL = 30
SLOW_INTERVAL = 15
MEDIUM_INTERVAL = 2
FAST_INTERVAL = 1

# Anrop mot Connected Vehicle-API:t per bil och dygn med grundintervallen ovan:
# snabb 2/min, medel 3 per 2 min, långsam 3 per 15 min, mycket långsam 4 per 30 min.
CALLS_PER_VEHICLE_PER_DAY = 2 * 1440 + 3 * 720 + 3 * 96 + 4 * 48

_LOGGER = logging.getLogger(__name__)


def interval_factor(vehicle_count: int) -> float:
    """Hur mycket intervallen förlängs för att alla bilar ska rymmas i dagsbudgeten."""
    return max(1.0, vehicle_count * CALLS_PER_VEHICLE_PER_DAY / DAILY_CALL_BUDGET)


@dataclass
class VolvoContext:
    """En bil."""

    api: SmgdVolvoApi
    vehicle: VolvoCarsVehicle
    supported_commands: list[str]


@dataclass
class VehicleRuntime:
    """Allt som hör till en bil."""

    context: VolvoContext
    fast_coordinator: VolvoFastIntervalCoordinator
    medium_coordinator: VolvoMediumIntervalCoordinator
    slow_coordinator: VolvoSlowIntervalCoordinator
    very_slow_coordinator: VolvoVerySlowIntervalCoordinator
    switches: dict[str, TimedCommandSwitch] = field(default_factory=dict)

    @property
    def vin(self) -> str:
        return self.context.vehicle.vin

    @property
    def interval_coordinators(self) -> tuple[VolvoBaseCoordinator, ...]:
        return (
            self.fast_coordinator,
            self.medium_coordinator,
            self.slow_coordinator,
            self.very_slow_coordinator,
        )


@dataclass
class SmgdVolvoData:
    """Kontot: token och alla valda bilar."""

    tokens: TokenManager
    vehicles: dict[str, VehicleRuntime]
    # Det som kräver omladdning när det ändras (se reload_key i __init__.py). Token ingår inte.
    reload_key: str = ""


type SmgdVolvoConfigEntry = ConfigEntry[SmgdVolvoData]
# Alias så plattformarna kan importera ett kort namn.
type VolvoConfigEntry = SmgdVolvoConfigEntry
type CoordinatorData = dict[str, VolvoCarsApiBaseModel | None]


def schedule_location_update(coordinator: VolvoBaseCoordinator) -> None:
    """Hämta bara positionen (efter låsning eller motorstopp)."""
    coordinator.vehicle_runtime.slow_coordinator.async_schedule_location_update()


def _is_invalid_api_field(api_field: VolvoCarsApiBaseModel | None) -> bool:
    if not api_field:
        return True
    return isinstance(api_field, VolvoCarsValueStatusField) and api_field.status == "ERROR"


class VolvoBaseCoordinator(DataUpdateCoordinator[CoordinatorData]):
    """Gemensam bas för intervallkoordinatorerna."""

    config_entry: SmgdVolvoConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: SmgdVolvoConfigEntry,
        context: VolvoContext,
        minutes: float,
        name: str,
        factor: float,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{name} ({context.vehicle.description.model})",
            update_interval=timedelta(minutes=minutes * factor),
        )
        self._api_calls: list[Callable[[], Coroutine[Any, Any, Any]]] = []
        self.context = context
        self.vehicle_runtime: VehicleRuntime = None  # type: ignore[assignment]  # sätts i __init__.py

    @override
    async def _async_setup(self) -> None:
        try:
            self._api_calls = await self._async_determine_api_calls()
        except ReauthRequired as err:
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN,
                translation_key="unauthorized",
                translation_placeholders={"message": str(err)},
            ) from err
        except VolvoApiException as err:
            raise ConfigEntryNotReady(str(err.message)) from err

        if not self._api_calls:
            self.update_interval = None

    @override
    async def _async_update_data(self) -> CoordinatorData:
        data: CoordinatorData = {}
        if not self._api_calls:
            return data

        valid = False
        exception: Exception | None = None
        results = await asyncio.gather(*(call() for call in self._api_calls), return_exceptions=True)

        for result in results:
            if isinstance(result, ReauthRequired):
                raise ConfigEntryAuthFailed(
                    translation_domain=DOMAIN,
                    translation_key="unauthorized",
                    translation_placeholders={"message": str(result)},
                ) from result

            if isinstance(result, VolvoApiException):
                # Ett enskilt anrop (även 401/403) – logga och fortsätt med de andra.
                _LOGGER.debug("%s – fel vid hämtning: %s", self.name, result.message)
                exception = exception or result
                continue

            if isinstance(result, BaseException):
                raise UpdateFailed(translation_domain=DOMAIN, translation_key="update_failed") from result

            api_data = cast(CoordinatorData, result)
            data |= {key: value for key, value in api_data.items() if not _is_invalid_api_field(value)}
            valid = True

        if not valid:
            raise UpdateFailed(translation_domain=DOMAIN, translation_key="update_failed") from exception

        return data

    def get_api_field(self, api_field: str | None) -> VolvoCarsApiBaseModel | None:
        return self.data.get(api_field) if self.data and api_field else None

    @abstractmethod
    async def _async_determine_api_calls(self) -> list[Callable[[], Coroutine[Any, Any, Any]]]:
        """Vilka anrop koordinatorn gör."""


class VolvoVerySlowIntervalCoordinator(VolvoBaseCoordinator):
    """Var 30:e minut (gånger faktorn)."""

    def __init__(self, hass: HomeAssistant, entry: SmgdVolvoConfigEntry, context: VolvoContext, factor: float) -> None:
        super().__init__(hass, entry, context, VERY_SLOW_INTERVAL, "Volvo mycket långsam", factor)

    @override
    async def _async_determine_api_calls(self) -> list[Callable[[], Coroutine[Any, Any, Any]]]:
        api = self.context.api
        return [
            api.async_get_command_accessibility,
            api.async_get_diagnostics,
            api.async_get_tyre_states,
            api.async_get_warnings,
        ]

    @override
    async def _async_update_data(self) -> CoordinatorData:
        data = await super()._async_update_data()
        if self.context.vehicle.has_battery_engine():
            data[DATA_BATTERY_CAPACITY] = VolvoCarsValue.from_dict(
                {"value": self.context.vehicle.battery_capacity_kwh}
            )
        return data


class VolvoSlowIntervalCoordinator(VolvoBaseCoordinator):
    """Var 15:e minut (gånger faktorn)."""

    def __init__(self, hass: HomeAssistant, entry: SmgdVolvoConfigEntry, context: VolvoContext, factor: float) -> None:
        super().__init__(hass, entry, context, SLOW_INTERVAL, "Volvo långsam", factor)
        self._location_supported = False
        self._location_update_task: asyncio.Task[None] | None = None

    def async_schedule_location_update(self) -> None:
        if not self._location_supported:
            return
        if self._location_update_task and not self._location_update_task.done():
            return
        self._location_update_task = self.config_entry.async_create_background_task(
            self.hass, self._async_update_location(), "SMGD Volvo position"
        )

    @override
    async def _async_determine_api_calls(self) -> list[Callable[[], Coroutine[Any, Any, Any]]]:
        api = self.context.api
        api_calls: list[Any] = [
            api.async_get_brakes_status,
            api.async_get_engine_warnings,
            api.async_get_odometer,
        ]

        # Volvo svarar 403 på positionen utanför EMEA – då hämtas den inte.
        location = None
        try:
            location = await api.async_get_location()
        except VolvoAuthException as ex:
            _LOGGER.debug("%s – positionen stöds inte: %s", self.name, ex.message)
        except VolvoApiException as ex:
            _LOGGER.debug("%s – positionen kunde inte provas: %s", self.name, ex.message)
            location = {"location": True}  # prova igen vid varje hämtning

        if location and location.get("location") is not None:
            api_calls.append(api.async_get_location)
            self._location_supported = True

        return api_calls

    async def _async_update_location(self) -> None:
        try:
            location = await self.context.api.async_get_location()
        except (VolvoApiException, ReauthRequired) as ex:
            _LOGGER.debug("%s – positionen kunde inte hämtas: %s", self.name, ex)
            return

        valid = {key: value for key, value in location.items() if not _is_invalid_api_field(value)}
        if valid:
            self.data = dict(self.data or {}) | valid
            self.async_update_listeners()


class VolvoMediumIntervalCoordinator(VolvoBaseCoordinator):
    """Varannan minut (gånger faktorn): motorstatus, statistik, bränsle och laddning."""

    def __init__(self, hass: HomeAssistant, entry: SmgdVolvoConfigEntry, context: VolvoContext, factor: float) -> None:
        super().__init__(hass, entry, context, MEDIUM_INTERVAL, "Volvo medel", factor)
        self._supported_capabilities: list[str] = []

    @override
    async def _async_update_data(self) -> CoordinatorData:
        previous_state = self.get_api_field("engineStatus")
        data = await super()._async_update_data()
        new_state = data.get("engineStatus")

        if (
            isinstance(previous_state, VolvoCarsValue)
            and previous_state.value == "RUNNING"
            and isinstance(new_state, VolvoCarsValue)
            and new_state.value
            and new_state.value != "RUNNING"
        ):
            schedule_location_update(self)

        return data

    @override
    async def _async_determine_api_calls(self) -> list[Callable[[], Coroutine[Any, Any, Any]]]:
        api = self.context.api
        vehicle = self.context.vehicle
        api_calls: list[Any] = [api.async_get_engine_status, api.async_get_statistics]

        if vehicle.has_battery_engine():
            try:
                capabilities = await api.async_get_energy_capabilities()
            except VolvoApiException as ex:
                _LOGGER.debug("%s – Energy-API:t stöds inte: %s", self.name, ex.message)
                capabilities = {}

            if capabilities.get("isSupported", False):

                def _normalize_key(key: str) -> str:
                    return "chargingStatus" if key == "chargingSystemStatus" else key

                self._supported_capabilities = [
                    _normalize_key(key)
                    for key, value in capabilities.items()
                    if isinstance(value, dict) and value.get("isSupported", False)
                ]
                api_calls.append(self._async_get_energy_state)

        if vehicle.has_combustion_engine():
            api_calls.append(api.async_get_fuel_status)

        return api_calls

    async def _async_get_energy_state(self) -> dict[str, VolvoCarsValueStatusField | None]:
        def _mark_ok(value: VolvoCarsValueStatusField | None) -> VolvoCarsValueStatusField | None:
            if value:
                value.status = "OK"
            return value

        energy_state = await self.context.api.async_get_energy_state()
        return {
            key: _mark_ok(value) for key, value in energy_state.items() if key in self._supported_capabilities
        }


class VolvoFastIntervalCoordinator(VolvoBaseCoordinator):
    """Varje minut (gånger faktorn): dörrar, lås och fönster."""

    def __init__(self, hass: HomeAssistant, entry: SmgdVolvoConfigEntry, context: VolvoContext, factor: float) -> None:
        super().__init__(hass, entry, context, FAST_INTERVAL, "Volvo snabb", factor)

    @override
    async def _async_determine_api_calls(self) -> list[Callable[[], Coroutine[Any, Any, Any]]]:
        api = self.context.api
        return [api.async_get_doors_status, api.async_get_window_states]

    @override
    async def _async_update_data(self) -> CoordinatorData:
        previous_state = self.get_api_field("centralLock")
        data = await super()._async_update_data()
        new_state = data.get("centralLock")

        if (
            isinstance(previous_state, VolvoCarsValue)
            and previous_state.value != "LOCKED"
            and isinstance(new_state, VolvoCarsValue)
            and new_state.value == "LOCKED"
        ):
            schedule_location_update(self)

        return data


def build_vehicle_runtime(
    hass: HomeAssistant, entry: SmgdVolvoConfigEntry, context: VolvoContext, vehicle_count: int
) -> VehicleRuntime:
    """Skapar en bils koordinatorer med intervall anpassade till antalet bilar."""
    factor = interval_factor(vehicle_count)
    runtime = VehicleRuntime(
        context=context,
        fast_coordinator=VolvoFastIntervalCoordinator(hass, entry, context, factor),
        medium_coordinator=VolvoMediumIntervalCoordinator(hass, entry, context, factor),
        slow_coordinator=VolvoSlowIntervalCoordinator(hass, entry, context, factor),
        very_slow_coordinator=VolvoVerySlowIntervalCoordinator(hass, entry, context, factor),
    )
    for coordinator in runtime.interval_coordinators:
        coordinator.vehicle_runtime = runtime
    return runtime

