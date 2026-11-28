"""SMGD Volvo – Home Assistant custom-integration.

En egen integration för Volvo som ersätter den inbyggda. Skillnader mot den inbyggda:

* Flera bilar i samma konfigurationspost, alla på samma Volvo-konto och token (delat lås).
* Robust auth (se ``auth.py``): tillfälliga fel ger aldrig ny inloggning.
* Reglagen för förvärmning och motorstart är toggle-switchar med optimistisk timer och
  Live Activity-nedräkning i stället för knappar.
"""

from __future__ import annotations

import asyncio
import logging

from volvocarsapi.models import VolvoApiException, VolvoAuthException, VolvoCarsVehicle

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import (
    ConfigEntryAuthFailed,
    ConfigEntryError,
    ConfigEntryNotReady,
)
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import SmgdVolvoApi
from .auth import ReauthRequired, TokenManager, VolvoOAuth2Implementation
from .const import (
    CONF_API_KEY,
    CONF_CLIENT_ID,
    CONF_CLIENT_SECRET,
    CONF_VINS,
    DOMAIN,
    PLATFORMS,
)
from .coordinator import (
    SmgdVolvoConfigEntry,
    SmgdVolvoData,
    VehicleRuntime,
    VolvoContext,
    build_vehicle_runtime,
)

_LOGGER = logging.getLogger(__name__)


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
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: SmgdVolvoConfigEntry) -> bool:
    """Ladda ur en konfigurationspost."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_update_listener(
    hass: HomeAssistant, entry: SmgdVolvoConfigEntry
) -> None:
    """Ladda om när alternativen (tider, notismål) ändrats."""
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
