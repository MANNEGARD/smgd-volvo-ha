"""Live Activities / Live Updates för förvärmning och motorstart.

Använder HA companion-appens Live Activities (iOS) / Live Updates (Android). Layouten ägs av
companion-appen; vi styr fälten den renderar (se ``live_payload.py``, som bygger notisdatat).

Kräver HA Core 2026.7.0+ och iOS 17.2+. Saknas det visas en vanlig notis.
"""

from __future__ import annotations

import logging

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceNotFound

from .const import ACTION_PREFIX, LIVE_TAG_PREFIX, NOTIFY_SERVICE_DOMAIN
from .live_payload import clear_payload, finished_payload, running_payload

_LOGGER = logging.getLogger(__name__)


def stop_action(vin: str, key: str) -> str:
    """Actionable-notification-id för Stoppa-knappen."""
    return f"{ACTION_PREFIX}_{vin}_{key}".upper()


def live_tag(vin: str, key: str) -> str:
    """Stabil tag så att samma Live Activity uppdateras i stället för att dupliceras."""
    return f"{LIVE_TAG_PREFIX}_{vin}_{key}".lower()


async def async_push_live_activity(
    hass: HomeAssistant,
    targets: list[str],
    *,
    tag: str,
    title: str,
    message: str,
    accent: str,
    icon: str,
    end_timestamp: int,
    remaining_seconds: int,
    total_seconds: int,
    short_text: str,
    action_id: str | None = None,
    update: bool = False,
) -> None:
    """Starta (``update=False``) eller tyst uppdatera en Live Activity med nedräkning."""
    await _async_send(
        hass,
        targets,
        running_payload(
            tag=tag,
            title=title,
            message=message,
            accent=accent,
            icon=icon,
            end_timestamp=end_timestamp,
            remaining_seconds=remaining_seconds,
            total_seconds=total_seconds,
            short_text=short_text,
            action_id=action_id,
            update=update,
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
    short_text: str,
) -> None:
    """Sista uppdateringen när tiden gått ut (full/klar, ingen nedräkning kvar)."""
    await _async_send(
        hass,
        targets,
        finished_payload(
            tag=tag,
            title=title,
            message=message,
            accent=accent,
            icon=icon,
            short_text=short_text,
        ),
    )


async def async_clear_live_activity(
    hass: HomeAssistant, targets: list[str], tag: str
) -> None:
    """Ta bort en Live Activity (t.ex. när reglaget stängs av manuellt)."""
    await _async_send(hass, targets, clear_payload(tag))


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
