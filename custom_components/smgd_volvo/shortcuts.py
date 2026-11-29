"""Webhook för genvägar på Apple Watch och iPhone (se ``shortcut_actions.py`` för varför).

En hemlig adress per konfigurationspost. Genvägen anropar den med Genvägars inbyggda åtgärd
"Hämta innehåll från URL" (metod POST), till exempel::

    https://<din-ha>/api/webhook/<id>?action=toggle_climatization

Svaret är en kort svensk text som genvägen kan visa eller låta Siri läsa upp.

Bara POST tas emot: en adress som öppnas med GET (t.ex. en länkförhandsvisning i Meddelanden)
får aldrig starta bilen. Adressen fungerar även utanför hemnätet (``local_only=False``), annars
skulle den inte fungera från klockan på stan. Den som känner till adressen kan starta värmaren,
så den visas bara i integrationens alternativ och kan bytas där.
"""

from __future__ import annotations

from http import HTTPStatus
import logging
import secrets
from typing import TYPE_CHECKING

from aiohttp import web

from homeassistant.components import webhook
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.network import NoURLAvailableError

from .const import CONF_WEBHOOK_ID, DOMAIN, NAME
from .selection import SelectionError, pick
from .shortcut_actions import (
    OP_START,
    ShortcutError,
    parse_body,
    parse_request,
    resolve_op,
    selection_message,
    success_message,
)

if TYPE_CHECKING:
    from .coordinator import SmgdVolvoConfigEntry

_LOGGER = logging.getLogger(__name__)


def new_webhook_id() -> str:
    return secrets.token_hex(32)


def async_register(hass: HomeAssistant, entry: SmgdVolvoConfigEntry) -> None:
    """Registrera postens webhook. Avregistreras när posten laddas ur."""
    webhook_id = entry.data[CONF_WEBHOOK_ID]

    async def _handle(hass: HomeAssistant, _webhook_id: str, request: web.Request) -> web.Response:
        return await _async_handle(hass, entry, request)

    webhook.async_register(
        hass,
        DOMAIN,
        f"{NAME} – genvägar",
        webhook_id,
        _handle,
        local_only=False,
        allowed_methods=["POST"],
    )
    entry.async_on_unload(lambda: webhook.async_unregister(hass, webhook_id))


def _text(message: str, status: int = HTTPStatus.OK) -> web.Response:
    return web.Response(text=message, status=status, content_type="text/plain", charset="utf-8")


async def _async_handle(hass: HomeAssistant, entry: SmgdVolvoConfigEntry, request: web.Request) -> web.Response:
    # Ett oväntat fel här får HA:s webhook att svara med ett tomt "OK", och då ser genvägen ut att
    # lyckas fast ingenting hände. Svara därför alltid med en text som säger vad som gick fel.
    try:
        return await _async_handle_request(entry, request)
    except Exception:
        _LOGGER.exception("Genvägsanropet kunde inte hanteras")
        return _text("Något gick fel i Home Assistant. Se loggen för SMGD Volvo.", HTTPStatus.INTERNAL_SERVER_ERROR)


async def _async_handle_request(entry: SmgdVolvoConfigEntry, request: web.Request) -> web.Response:
    # Anrop via Nabu Casas molnadress kommer som HA:s MockRequest, som saknar bl.a. can_read_body.
    # text() finns både där och i en vanlig aiohttp-förfrågan.
    body = parse_body(await request.text())

    try:
        req = parse_request(request.query, body)
    except ShortcutError as err:
        return _text(err.message, err.status)

    runtime_data = getattr(entry, "runtime_data", None)
    vehicles = runtime_data.vehicles if runtime_data else {}
    available = {
        vin: switch
        for vin, runtime in vehicles.items()
        if (switch := runtime.switches.get(req.switch_key)) is not None
    }
    try:
        switches = pick(available, req.vin)
    except SelectionError as err:
        cars = [
            f"{vehicles[vin].context.vehicle.description.model} ({vin})" for vin in sorted(vehicles)
        ]
        return _text(selection_message(err.key, cars), HTTPStatus.BAD_REQUEST)

    switch = switches[0]
    op = resolve_op(req.op, switch.is_on)
    try:
        if op == OP_START:
            await switch.async_start(req.minutes)
        else:
            await switch.async_turn_off()
    except HomeAssistantError as err:
        _LOGGER.warning("Genväg: %s %s misslyckades: %s", req.switch_key, op, err)
        detail = str(err).strip()
        message = "Bilen tog inte emot kommandot." + (f" {detail}" if detail else "")
        return _text(message, HTTPStatus.BAD_GATEWAY)

    return _text(success_message(req.switch_key, op, switch.end_clock() if op == OP_START else None))


async def async_base_url(hass: HomeAssistant, webhook_id: str) -> str | None:
    """Adressen som genvägen ska anropa. Nabu Casa ger en molnadress som alltid nås utifrån."""
    if "cloud" in hass.config.components:
        from homeassistant.components import cloud  # noqa: PLC0415

        if cloud.async_active_subscription(hass):
            try:
                return await cloud.async_get_or_create_cloudhook(hass, webhook_id)
            except (HomeAssistantError, ValueError) as err:
                _LOGGER.warning("Molnadressen för genvägar kunde inte skapas: %s", err)
    try:
        return webhook.async_generate_url(hass, webhook_id, allow_internal=False, prefer_external=True)
    except NoURLAvailableError:
        return None
