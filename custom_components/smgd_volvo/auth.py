"""Inloggning mot Volvo ID och förnyelse av token.

Varför egen kod i stället för HA:s OAuth2Session (som den inbyggda integrationen använder):

* Tillfälliga fel (nätverk, timeout, 5xx, 429) vid förnyelse ger ALDRIG ny inloggning – bara ett nytt
  försök senare. Bara när Volvo uttryckligen säger att behörigheten är ogiltig (``invalid_grant`` m.fl.)
  behövs ny inloggning.
* Ett 401 från API:t ger exakt en förnyelse och ett nytt försök innan något räknas som fel.
* Ett 403 (bilen eller appen saknar stöd/behörighet för en ändpunkt) ger aldrig ny inloggning.
* Alla bilar på kontot delar en token och ett lås, så två förnyelser kan inte krocka och
  ogiltigförklara varandras roterade refresh token.
* Den nya tokenen sparas i konfigurationsposten direkt efter varje förnyelse.
* Rätt Volvo ID-server väljs efter Client ID (nya ``vid-dc-``-appar mot auth.volvocars.com,
  gamla ``dc-``-appar mot den gamla servern som stängs 2027-01-31), och klienten autentiseras med
  HTTP Basic som Volvo dokumenterar.
"""

from __future__ import annotations

import asyncio
import base64
import logging
import time
from dataclasses import dataclass
from http import HTTPStatus
from typing import Any, cast

from aiohttp import ClientError
from volvocarsapi.auth import AccessTokenManager
from volvocarsapi.models import VolvoApiException

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.config_entry_oauth2_flow import (
    LocalOAuth2ImplementationWithPkce,
)

from .const import CONF_TOKEN, DOMAIN

_LOGGER = logging.getLogger(__name__)

# Felkoder från token-ändpunkten som betyder att behörigheten verkligen är borta.
REAUTH_ERRORS = frozenset({"invalid_grant", "invalid_client", "unauthorized_client"})
# Förnya så här många sekunder innan access token löper ut.
REFRESH_MARGIN = 60
_TOKEN_TIMEOUT = 30

# Volvo ID-server väljs utifrån Client ID. Inlineat här (i stället för volvocarsapi.get_volvoid_server)
# så integrationen fungerar oavsett volvocarsapi-version – 0.5.0 (som HA:s inbyggda Volvo-integration
# använder) saknar både get_volvoid_server och den nya serverns scopes.
_LEGACY_CLIENT_ID_PREFIX = "dc-"  # nya appar börjar på "vid-dc-"; gamla på "dc-"

# Laddboxstyrning begärs aldrig.
_EXCLUDED_SCOPES: frozenset[str] = frozenset(
    {"energy_device:wallbox:write", "energy_device:wallbox:control"}
)

_NEW_SCOPES: tuple[str, ...] = (
    "openid", "conve:battery_charge_level", "conve:brake_status",
    "conve:climatization_start_stop", "conve:command_accessibility", "conve:commands",
    "conve:connectivity_status", "conve:diagnostics_engine_status",
    "conve:diagnostics_workshop", "conve:doors_status", "conve:engine_status",
    "conve:environment", "conve:fuel_status", "conve:lock_status", "conve:navigation",
    "conve:odometer_status", "conve:trip_statistics", "conve:tyre_status",
    "conve:vehicle_relation", "conve:warnings", "conve:windows_status",
    "energy:capability:read", "energy:state:read",
    "energy_device:user_id_token:readwrite", "energy_device:wallbox:read",
    "conve:lock", "conve:unlock", "conve:engine_start_stop", "conve:honk_flash",
    "location:read", "energy_device:wallbox:write", "energy_device:wallbox:control",
)

_LEGACY_SCOPES: tuple[str, ...] = (
    "openid", "conve:battery_charge_level", "conve:brake_status",
    "conve:climatization_start_stop", "conve:command_accessibility", "conve:commands",
    "conve:diagnostics_engine_status", "conve:diagnostics_workshop", "conve:doors_status",
    "conve:engine_status", "conve:fuel_status", "conve:lock_status",
    "conve:odometer_status", "conve:trip_statistics", "conve:tyre_status",
    "conve:vehicle_relation", "conve:warnings", "conve:windows_status",
    "energy:capability:read", "energy:state:read", "conve:lock", "conve:unlock",
    "conve:engine_start_stop", "conve:honk_flash", "location:read",
)


@dataclass(frozen=True)
class _VolvoIdServer:
    """En Volvo ID-server (ersätter volvocarsapi.auth.VolvoIdServer)."""

    authorize_url: str
    token_url: str
    all_scopes: tuple[str, ...]


_NEW_SERVER = _VolvoIdServer(
    "https://auth.volvocars.com/realms/volvocars/protocol/openid-connect/auth",
    "https://auth.volvocars.com/realms/volvocars/protocol/openid-connect/token",
    _NEW_SCOPES,
)
_LEGACY_SERVER = _VolvoIdServer(
    "https://volvoid.eu.volvocars.com/as/authorization.oauth2",
    "https://volvoid.eu.volvocars.com/as/token.oauth2",
    _LEGACY_SCOPES,
)


def _get_volvoid_server(client_id: str) -> _VolvoIdServer:
    """Rätt Volvo ID-server utifrån Client ID."""
    return (
        _LEGACY_SERVER
        if client_id.startswith(_LEGACY_CLIENT_ID_PREFIX)
        else _NEW_SERVER
    )


def scopes_for(client_id: str) -> list[str]:
    """Behörigheterna som begärs vid inloggning (samma som den inbyggda integrationen + motorstart)."""
    server = _get_volvoid_server(client_id)
    return [s for s in server.all_scopes if s not in _EXCLUDED_SCOPES]


class ReauthRequired(Exception):
    """Volvo säger att behörigheten är ogiltig – användaren måste logga in igen."""


class TokenTemporarilyUnavailable(VolvoApiException):
    """Token kunde inte förnyas just nu (nätverk, timeout, 5xx, 429). Försök igen senare."""


class TokenRequestError(Exception):
    """Token-ändpunkten svarade med ett fel."""

    def __init__(self, status: int | None, error: str, description: str) -> None:
        super().__init__(f"{status} {error}: {description}")
        self.status = status
        self.error = error
        self.description = description

    @property
    def needs_reauth(self) -> bool:
        return self.status in (HTTPStatus.BAD_REQUEST, HTTPStatus.UNAUTHORIZED) and self.error in REAUTH_ERRORS


class VolvoOAuth2Implementation(LocalOAuth2ImplementationWithPkce):
    """OAuth2 med PKCE mot rätt Volvo ID-server, klienten autentiseras med HTTP Basic."""

    def __init__(self, hass: HomeAssistant, client_id: str, client_secret: str) -> None:
        server = _get_volvoid_server(client_id)
        super().__init__(
            hass,
            DOMAIN,
            client_id,
            server.authorize_url,
            server.token_url,
            client_secret,
        )
        self._basic = base64.b64encode(f"{client_id}:{client_secret}".encode()).decode()

    @property
    def name(self) -> str:
        return "Volvo ID"

    @property
    def extra_authorize_data(self) -> dict:
        return super().extra_authorize_data | {"scope": " ".join(scopes_for(self.client_id))}

    async def _async_refresh_token(self, token: dict) -> dict:
        new_token = await self._token_request(
            {"grant_type": "refresh_token", "refresh_token": token["refresh_token"]}
        )
        # Roterar inte Volvo refresh token behålls den gamla.
        new_token.setdefault("refresh_token", token["refresh_token"])
        return {**token, **new_token}

    async def _token_request(self, data: dict) -> dict:
        session = async_get_clientsession(self.hass)
        try:
            async with asyncio.timeout(_TOKEN_TIMEOUT):
                resp = await session.post(
                    self.token_url,
                    data=data,
                    headers={"Authorization": f"Basic {self._basic}", "Accept": "application/json"},
                )
                try:
                    body = await resp.json(content_type=None)
                except ValueError:
                    body = {}
        except (ClientError, TimeoutError) as err:
            raise TokenRequestError(None, type(err).__name__, "nätverksfel") from err

        if resp.status >= 400 or not isinstance(body, dict):
            body = body if isinstance(body, dict) else {}
            raise TokenRequestError(
                resp.status, str(body.get("error", "unknown")), str(body.get("error_description", ""))
            )
        return cast(dict, body)


class TokenManager(AccessTokenManager):
    """Ger en giltig access token till alla bilar på kontot och förnyar vid behov."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, impl: VolvoOAuth2Implementation) -> None:
        super().__init__(async_get_clientsession(hass))
        self._hass = hass
        self._entry = entry
        self._impl = impl
        self._lock = asyncio.Lock()

    @property
    def token(self) -> dict[str, Any]:
        return cast(dict[str, Any], self._entry.data[CONF_TOKEN])

    def _valid(self) -> bool:
        return float(self.token.get("expires_at", 0)) > time.time() + REFRESH_MARGIN

    async def async_get_access_token(self) -> str:
        async with self._lock:
            if not self._valid():
                await self._async_refresh()
            return str(self.token["access_token"])

    async def async_force_refresh(self, used_token: str) -> None:
        """Förnya efter ett 401 – om ingen annan redan har gjort det sedan ``used_token`` hämtades."""
        async with self._lock:
            if self.token.get("access_token") == used_token:
                await self._async_refresh()

    async def _async_refresh(self) -> None:
        try:
            new_token = await self._impl.async_refresh_token(dict(self.token))
        except TokenRequestError as err:
            if err.needs_reauth:
                _LOGGER.warning("Volvo avvisade behörigheten (%s) – ny inloggning krävs", err.error)
                raise ReauthRequired(err.error) from err
            _LOGGER.info("Token kunde inte förnyas just nu (%s) – försöker igen senare", err)
            raise TokenTemporarilyUnavailable(str(err), "token refresh", status=err.status) from err

        self._hass.config_entries.async_update_entry(
            self._entry, data={**self._entry.data, CONF_TOKEN: new_token}
        )
        _LOGGER.debug("Token förnyad, giltig %s s", new_token.get("expires_in"))
