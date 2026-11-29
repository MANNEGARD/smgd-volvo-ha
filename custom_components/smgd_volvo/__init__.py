"""SMGD Volvo – Home Assistant custom-integration.

En egen integration för Volvo som ersätter den inbyggda. Skillnader mot den inbyggda:

* Flera bilar i samma konfigurationspost, alla på samma Volvo-konto och token (delat lås).
* Robust auth (se ``auth.py``): tillfälliga fel ger aldrig ny inloggning.
* Reglagen för förvärmning och motorstart är toggle-switchar med optimistisk timer och
  Live Activity-nedräkning i stället för knappar.
"""

from __future__ import annotations

import asyncio
import json
import logging

from volvocarsapi.models import VolvoApiException, VolvoAuthException, VolvoCarsVehicle
import voluptuous as vol

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import (
    ConfigEntryAuthFailed,
    ConfigEntryError,
    ConfigEntryNotReady,
    ServiceValidationError,
)
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from .api import SmgdVolvoApi
from .auth import ReauthRequired, TokenManager, VolvoOAuth2Implementation
from .const import (
    ATTR_MINUTES,
    ATTR_VIN,
    CONF_API_KEY,
    CONF_CLIENT_ID,
    CONF_CLIENT_SECRET,
    CONF_VINS,
    CONF_WEBHOOK_ID,
    DOMAIN,
    PLATFORMS,
    SERVICE_START_CLIMATIZATION,
    SERVICE_START_ENGINE,
    SERVICE_STOP_CLIMATIZATION,
    SERVICE_STOP_ENGINE,
)
from .coordinator import (
    SmgdVolvoConfigEntry,
    SmgdVolvoData,
    VehicleRuntime,
    VolvoContext,
    build_vehicle_runtime,
)
from .selection import SelectionError, pick
from .shortcuts import async_register as async_register_shortcuts
from .shortcuts import new_webhook_id

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

_SERVICE_START_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_VIN): cv.string,
        vol.Optional(ATTR_MINUTES): vol.All(vol.Coerce(int), vol.Range(min=1, max=60)),
    }
)
_SERVICE_STOP_SCHEMA = vol.Schema({vol.Optional(ATTR_VIN): cv.string})


def _loaded_entries(hass: HomeAssistant) -> list[SmgdVolvoConfigEntry]:
    return [
        entry
        for entry in hass.config_entries.async_entries(DOMAIN)
        if entry.state is ConfigEntryState.LOADED
    ]


async def _async_run_switch(
    hass: HomeAssistant, switch_key: str, call: ServiceCall, start: bool
) -> None:
    """Kör start/stopp på rätt bils switch (climatization eller engine)."""
    minutes = call.data.get(ATTR_MINUTES)

    available = {
        stored_vin: switch
        for entry in _loaded_entries(hass)
        for stored_vin, runtime in entry.runtime_data.vehicles.items()
        if (switch := runtime.switches.get(switch_key)) is not None
    }
    try:
        switches = pick(available, call.data.get(ATTR_VIN))
    except SelectionError as err:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key=err.key,
            translation_placeholders={"vins": ", ".join(err.vins)},
        ) from err

    for switch in switches:
        if start:
            await switch.async_start(minutes)
        else:
            await switch.async_turn_off()


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Registrera tjänster (anropbara från automationer och Siri Shortcuts)."""

    async def _start_climatization(call: ServiceCall) -> None:
        await _async_run_switch(hass, "climatization", call, start=True)

    async def _stop_climatization(call: ServiceCall) -> None:
        await _async_run_switch(hass, "climatization", call, start=False)

    async def _start_engine(call: ServiceCall) -> None:
        await _async_run_switch(hass, "engine", call, start=True)

    async def _stop_engine(call: ServiceCall) -> None:
        await _async_run_switch(hass, "engine", call, start=False)

    hass.services.async_register(
        DOMAIN, SERVICE_START_CLIMATIZATION, _start_climatization, schema=_SERVICE_START_SCHEMA
    )
    hass.services.async_register(
        DOMAIN, SERVICE_STOP_CLIMATIZATION, _stop_climatization, schema=_SERVICE_STOP_SCHEMA
    )
    hass.services.async_register(
        DOMAIN, SERVICE_START_ENGINE, _start_engine, schema=_SERVICE_START_SCHEMA
    )
    hass.services.async_register(
        DOMAIN, SERVICE_STOP_ENGINE, _stop_engine, schema=_SERVICE_STOP_SCHEMA
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: SmgdVolvoConfigEntry) -> bool:
    """Sätt upp integrationen från en konfigurationspost."""
    implementation = VolvoOAuth2Implementation(
        hass, entry.data[CONF_CLIENT_ID], entry.data[CONF_CLIENT_SECRET]
    )
    tokens = TokenManager(hass, entry, implementation)
    session = async_get_clientsession(hass)
    api_key = entry.data[CONF_API_KEY]
    vins: list[str] = list(entry.data[CONF_VINS])

    if not vins:
        raise ConfigEntryError(translation_domain=DOMAIN, translation_key="no_vehicle")

    # Säkerställ att vi har en giltig token innan bilarna läses in. Tillfälliga fel ger
    # ConfigEntryNotReady (nytt försök senare), inte ny inloggning.
    try:
        await tokens.async_get_access_token()
    except ReauthRequired as err:
        raise ConfigEntryAuthFailed(
            translation_domain=DOMAIN,
            translation_key="unauthorized",
            translation_placeholders={"message": str(err)},
        ) from err
    except VolvoApiException as err:
        raise ConfigEntryNotReady(str(err.message)) from err

    vehicles: dict[str, VehicleRuntime] = {}
    for vin in vins:
        api = SmgdVolvoApi(session, tokens, api_key, vin)
        vehicle = await _async_load_vehicle(api)
        supported_commands = await _async_load_supported_commands(api)
        context = VolvoContext(api, vehicle, supported_commands)
        vehicles[vin] = build_vehicle_runtime(hass, entry, context, len(vins))

    await asyncio.gather(
        *(
            coordinator.async_config_entry_first_refresh()
            for runtime in vehicles.values()
            for coordinator in runtime.interval_coordinators
        )
    )

    entry.runtime_data = SmgdVolvoData(tokens=tokens, vehicles=vehicles)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    # Hemlig adress för genvägar på Apple Watch/iPhone (se shortcuts.py). Skapas första gången.
    if not entry.data.get(CONF_WEBHOOK_ID):
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, CONF_WEBHOOK_ID: new_webhook_id()}
        )
    async_register_shortcuts(hass, entry)

    entry.runtime_data.reload_key = reload_key(entry)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: SmgdVolvoConfigEntry) -> bool:
    """Ladda ur en konfigurationspost."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


def reload_key(entry: SmgdVolvoConfigEntry) -> str:
    """Det i posten som kräver omladdning: alternativen, valda bilar och genvägsadressen.

    Token ingår inte. Den sparas i posten vid varje förnyelse – ofta var fjärde minut, eftersom Volvos
    access token kan gälla bara fem minuter. Till och med 0.1.9 laddades hela integrationen om vid
    varje sådan förnyelse: alla entiteter blev otillgängliga en stund, allt hämtades på nytt från
    Volvo (dygnskvoten) och reglagen tappade det de visste om motorstatusen.
    """
    return json.dumps(
        {
            "options": entry.options,
            "vins": list(entry.data.get(CONF_VINS, [])),
            "webhook": entry.data.get(CONF_WEBHOOK_ID),
        },
        sort_keys=True,
        default=str,
    )


async def _async_update_listener(
    hass: HomeAssistant, entry: SmgdVolvoConfigEntry
) -> None:
    """Ladda om bara när något annat än token har ändrats."""
    runtime_data = getattr(entry, "runtime_data", None)
    if runtime_data is not None and runtime_data.reload_key == reload_key(entry):
        return
    await hass.config_entries.async_reload(entry.entry_id)


async def _async_load_vehicle(api: SmgdVolvoApi) -> VolvoCarsVehicle:
    try:
        vehicle = await api.async_get_vehicle_details()
    except ReauthRequired as err:
        raise ConfigEntryAuthFailed(
            translation_domain=DOMAIN,
            translation_key="unauthorized",
            translation_placeholders={"message": str(err)},
        ) from err
    except VolvoAuthException as err:
        raise ConfigEntryAuthFailed(
            translation_domain=DOMAIN,
            translation_key="unauthorized",
            translation_placeholders={"message": err.message},
        ) from err
    except VolvoApiException as err:
        raise ConfigEntryNotReady(str(err.message)) from err

    if vehicle is None:
        raise ConfigEntryError(translation_domain=DOMAIN, translation_key="no_vehicle")

    return vehicle


async def _async_load_supported_commands(api: SmgdVolvoApi) -> list[str]:
    try:
        commands = await api.async_get_commands()
    except ReauthRequired as err:
        raise ConfigEntryAuthFailed(
            translation_domain=DOMAIN,
            translation_key="unauthorized",
            translation_placeholders={"message": str(err)},
        ) from err
    except VolvoAuthException as err:
        raise ConfigEntryAuthFailed(
            translation_domain=DOMAIN,
            translation_key="unauthorized",
            translation_placeholders={"message": err.message},
        ) from err
    except VolvoApiException as err:
        raise ConfigEntryNotReady(str(err.message)) from err

    return [c.command for c in commands if c is not None]
