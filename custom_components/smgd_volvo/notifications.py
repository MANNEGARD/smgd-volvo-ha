"""Live Activities / Live Updates för förvärmning och motorstart.

Använder Home Assistant companion-appens Live Activities (iOS) / Live Updates (Android):
en notis med ``live_update: true`` + en stabil ``tag`` blir en Live Activity. Med
``chronometer: true`` + ``when``/``when_relative`` räknar *telefonen* ner på enheten – vi behöver
alltså inte pusha varje minut (iOS strypar annars). Själva sluttiden skrivs ut i meddelandet, så
användaren ser både nedräkning (chronometer) och klockslag.

Kräver companion-app 2026.9.0+ / HA Core 2026.7.0+ / iOS 17.2+. Saknas det, visas en vanlig notis
i stället (ingen krasch). "Stoppa"-knappen är en actionable notification; om Live Activity-ytan inte
visar knappen kan reglaget alltid stängas av från Home Assistant.
"""

from __future__ import annotations

import logging

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceNotFound

from .const import ACTION_PREFIX, LIVE_TAG_PREFIX, NOTIFY_SERVICE_DOMAIN

_LOGGER = logging.getLogger(__name__)


def stop_action(vin: str, key: str) -> str:
    """Actionable-notification-id för Stoppa-knappen."""
    return f"{ACTION_PREFIX}_{vin}_{key}".upper()


def live_tag(vin: str, key: str) -> str:
    """Stabil tag så att samma Live Activity uppdateras i stället för att dupliceras."""
    return f"{LIVE_TAG_PREFIX}_{vin}_{key}".lower()


async def async_start_live_activity(
    hass: HomeAssistant,
    targets: list[str],
    *,
    tag: str,
    action_id: str,
    title: str,
    message: str,
    remaining_seconds: int,
    total_seconds: int,
    color: str,
    icon: str,
) -> None:
    """Starta/uppdatera en Live Activity med nedräkning på enheten."""
    total = max(1, int(total_seconds))
    remaining = max(0, int(remaining_seconds))
    data = {
        "tag": tag,
        "live_update": True,
        "chronometer": True,
        "when": remaining,
        "when_relative": True,
        "progress": total - remaining,
        "progress_max": total,
        "notification_icon": icon,
        "notification_icon_color": color,
        "color": color,
        "actions": [{"action": action_id, "title": "Stoppa", "destructive": True}],
    }
    await _async_notify(hass, targets, title, message, data)


async def async_finish_live_activity(
    hass: HomeAssistant,
    targets: list[str],
    *,
    tag: str,
    title: str,
    message: str,
    color: str,
    icon: str,
) -> None:
    """Sista uppdateringen när tiden gått ut (full progress, ingen nedräkning kvar)."""
    data = {
        "tag": tag,
        "live_update": True,
        "chronometer": False,
        "progress": 1,
        "progress_max": 1,
        "notification_icon": icon,
        "notification_icon_color": color,
        "color": color,
    }
    await _async_notify(hass, targets, title, message, data)


async def async_clear_live_activity(
    hass: HomeAssistant, targets: list[str], tag: str
) -> None:
    """Ta bort en Live Activity (t.ex. när reglaget stängs av manuellt)."""
    for target in targets:
        await _async_call(
            hass, target, {"message": "clear_notification", "data": {"tag": tag}}
        )


async def _async_notify(
    hass: HomeAssistant,
    targets: list[str],
    title: str,
    message: str,
    data: dict,
) -> None:
    for target in targets:
        await _async_call(
            hass, target, {"title": title, "message": message, "data": data}
        )


async def _async_call(hass: HomeAssistant, target: str, payload: dict) -> None:
    try:
        await hass.services.async_call(
            NOTIFY_SERVICE_DOMAIN, target, payload, blocking=False
        )
    except ServiceNotFound:
        _LOGGER.warning(
            "Notis-tjänsten notify.%s finns inte – hoppar över livenotisen", target
        )
    except HomeAssistantError as err:
        _LOGGER.warning("Kunde inte skicka notis via notify.%s: %s", target, err)
