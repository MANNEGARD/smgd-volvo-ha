"""Live Activities / Live Updates för förvärmning och motorstart.

Använder HA companion-appens Live Activities (iOS) / Live Updates (Android). Layouten ägs av
companion-appen; vi styr fälten den renderar: titel, meddelande, färgtema (bakgrund/text/progress),
en nedräknings-chronometer (tickar på enheten) och en progressbar som dräneras. Progressbaren
uppdateras med glesa tysta pushar (``alert_once``) så procenten faktiskt rör sig – chronometern
sköter sekunderna lokalt utan pushar.

Kräver companion-app 2026.9.0+ / HA Core 2026.7.0+ / iOS 17.2+. Saknas det visas en vanlig notis.
"""

from __future__ import annotations

import logging

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceNotFound

from .const import ACTION_PREFIX, LIVE_TAG_PREFIX, NOTIFY_SERVICE_DOMAIN

_LOGGER = logging.getLogger(__name__)

# Lock Screen-tema (mörkt, Volvo-aktigt).
BG_COLOR = "#15171C"
TEXT_COLOR = "#F4F5F7"


def stop_action(vin: str, key: str) -> str:
    """Actionable-notification-id för Stoppa-knappen."""
    return f"{ACTION_PREFIX}_{vin}_{key}".upper()


def live_tag(vin: str, key: str) -> str:
    """Stabil tag så att samma Live Activity uppdateras i stället för att dupliceras."""
    return f"{LIVE_TAG_PREFIX}_{vin}_{key}".lower()


def _payload(
    *,
    tag: str,
    title: str,
    message: str,
    accent: str,
    icon: str,
    remaining_seconds: int,
    total_seconds: int,
    action_id: str | None = None,
    finished: bool = False,
) -> dict:
    data: dict = {
        "tag": tag,
        "live_update": True,
        "notification_icon": icon,
        "notification_icon_color": accent,
        "color": accent,
        "background_color": BG_COLOR,
        "text_color": TEXT_COLOR,
        "progress_bar_color": accent,
        "relevance_score": 0.9,
        "alert_once": True,
    }
    if finished:
        data["progress"] = 1
        data["progress_max"] = 1
    else:
        remaining = max(0, int(remaining_seconds))
        data["chronometer"] = True
        data["when"] = remaining
        data["when_relative"] = True
        data["progress"] = remaining
        data["progress_max"] = max(1, int(total_seconds))
        data["progress_bar_direction"] = "decreasing"
    if action_id:
        data["actions"] = [{"action": action_id, "title": "Stoppa", "destructive": True}]
    return {"title": title, "message": message, "data": data}


async def async_push_live_activity(
    hass: HomeAssistant,
    targets: list[str],
    *,
    tag: str,
    title: str,
    message: str,
    accent: str,
    icon: str,
    remaining_seconds: int,
    total_seconds: int,
    action_id: str | None = None,
) -> None:
    """Starta eller uppdatera en Live Activity med nedräkning och dränerande progressbar."""
    await _async_send(
        hass,
        targets,
        _payload(
            tag=tag,
            title=title,
            message=message,
            accent=accent,
            icon=icon,
            remaining_seconds=remaining_seconds,
            total_seconds=total_seconds,
            action_id=action_id,
        ),
    )


async def async_finish_live_activity(
    hass: HomeAssistant,
    targets: list[str],
    *,
    tag: str,
    title: str,
    message: str,
    accent: str,
    icon: str,
) -> None:
    """Sista uppdateringen när tiden gått ut (full/klar, ingen nedräkning kvar)."""
    await _async_send(
        hass,
        targets,
        _payload(
            tag=tag,
            title=title,
            message=message,
            accent=accent,
            icon=icon,
            remaining_seconds=0,
            total_seconds=1,
            finished=True,
        ),
    )


async def async_clear_live_activity(
    hass: HomeAssistant, targets: list[str], tag: str
) -> None:
    """Ta bort en Live Activity (t.ex. när reglaget stängs av manuellt)."""
    for target in targets:
        await _async_call(
            hass, target, {"message": "clear_notification", "data": {"tag": tag}}
        )


async def _async_send(
    hass: HomeAssistant, targets: list[str], payload: dict
) -> None:
    for target in targets:
        await _async_call(hass, target, payload)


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
