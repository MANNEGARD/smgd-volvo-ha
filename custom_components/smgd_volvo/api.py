"""Volvo-API:t med SMGD:s felhantering ovanpå biblioteket ``volvocarsapi``."""

from __future__ import annotations

import logging
from http import HTTPStatus
from typing import Any, override

from aiohttp import ClientSession
from volvocarsapi.api import VolvoCarsApi
from volvocarsapi.models import VolvoApiException, VolvoAuthException

from .auth import TokenManager

_LOGGER = logging.getLogger(__name__)


class VolvoForbidden(VolvoAuthException):
    """403: bilen eller appen saknar stöd/behörighet för ändpunkten. Kräver aldrig ny inloggning.

    Ärver ``VolvoAuthException`` så att bibliotekets och koordinatorernas befintliga hantering av
    "stöds inte" (t.ex. positionen utanför EMEA) fungerar som förut.
    """


class SmgdVolvoApi(VolvoCarsApi):
    """En bil. Delar ``TokenManager`` med kontots övriga bilar."""

    def __init__(self, session: ClientSession, tokens: TokenManager, api_key: str, vin: str) -> None:
        super().__init__(session, tokens, api_key, vin)
        self._tokens = tokens
        self._last_token = ""

    @override
    async def async_get_access_token(self) -> str:
        token = await super().async_get_access_token()
        self._last_token = token
        return token

    @override
    async def _async_request(
        self,
        method: str,
        url: str,
        *,
        operation: str,
        body: dict[str, Any] | None = None,
        vin: str = "",
    ) -> dict[str, Any]:
        for attempt in (1, 2):
            try:
                return await super()._async_request(method, url, operation=operation, body=body, vin=vin)
            except VolvoAuthException as err:
                if isinstance(err, VolvoForbidden):
                    raise
                if err.status == HTTPStatus.FORBIDDEN:
                    raise VolvoForbidden(err.message, operation, status=err.status) from err
                if err.status == HTTPStatus.UNAUTHORIZED and attempt == 1:
                    _LOGGER.debug("401 på %s – förnyar token och försöker en gång till", operation)
                    await self._tokens.async_force_refresh(self._last_token)
                    continue
                # 401 även med en färsk token: troligen fel API-nyckel, inte inloggningen.
                raise VolvoApiException(err.message, operation, status=err.status) from err
        raise VolvoApiException("401", operation, status=HTTPStatus.UNAUTHORIZED)  # pragma: no cover
