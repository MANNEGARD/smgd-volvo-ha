"""Notisdata för Live Activities (iOS) och Live Updates (Android).

Modulen importerar ingenting från Home Assistant, så att den kan provas fristående
(``tests/test_live_payload.py``). Fälten följer companion-appens dokumentation
(https://companion.home-assistant.io/docs/notifications/live-activities):

* ``live_update`` + ``tag`` startar aktiviteten; samma ``tag`` uppdaterar den på plats.
* ``chronometer`` + ``when`` ger en nedräkning som tickar på telefonen utan fler pushar. ``when`` är
  sluttiden som Unix-tid: då visar nedräkningen rätt även om en uppdatering når telefonen sent.
* ``progress``/``progress_max`` ger stapeln; ``progress_bar_direction: decreasing`` låter den tömmas.
* Dynamic Islands kompakta läge visar ikonen och ett värde: nedräkningen när ``chronometer`` är
  satt. ``critical_text`` ERSÄTTER nedräkningen där ("critical_text always shows"), så fältet skickas
  inte medan nedräkningen går – bara i slutläget, där det inte finns någon nedräkning att visa.
* På låsskärmen ersätter nedräkningen meddelanderaden. Det som ska synas hela tiden (vilken funktion
  det gäller) står därför i rubriken.
* ``silent`` (iOS) sänker pushprioriteten för uppdateringar: ingen ny avisering, och iOS stryper
  täta uppdateringar med hög prioritet. Har ingen verkan på starten.
* ``alert_once`` gör detsamma på Android.
* ``relevance_score`` måste skickas med varje uppdatering.
"""

from __future__ import annotations

from typing import Any

# Låsskärmens tema (mörkt).
BG_COLOR = "#15171C"
TEXT_COLOR = "#F4F5F7"

# Companion-appen godtar bokstäver, siffror, bindestreck och understreck, högst 64 tecken.
TAG_MAX_LENGTH = 64

CLEAR_MESSAGE = "clear_notification"


def _base(tag: str, accent: str, icon: str) -> dict[str, Any]:
    return {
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


def running_payload(
    *,
    tag: str,
    title: str,
    message: str,
    accent: str,
    icon: str,
    end_timestamp: int,
    remaining_seconds: int,
    total_seconds: int,
    action_id: str | None = None,
    stop_title: str = "Stoppa",
    update: bool = False,
) -> dict[str, Any]:
    """Start (``update=False``) eller tyst uppdatering (``update=True``) av en pågående nedräkning."""
    total = max(1, int(total_seconds))
    remaining = max(0, min(total, int(remaining_seconds)))
    data = _base(tag, accent, icon)
    data.update(
        {
            "chronometer": True,
            "when": int(end_timestamp),
            "progress": remaining,
            "progress_max": total,
            "progress_bar_direction": "decreasing",
        }
    )
    if update:
        data["silent"] = True
    if action_id:
        data["actions"] = [
            {
                "action": action_id,
                "title": stop_title,
                "destructive": True,
                "icon": "sfsymbols:stop.fill",
            }
        ]
    return {"title": title, "message": message, "data": data}


def finished_payload(
    *,
    tag: str,
    title: str,
    message: str,
    accent: str,
    icon: str,
    short_text: str,
) -> dict[str, Any]:
    """Sista uppdateringen när tiden gått ut: full stapel, ingen nedräkning."""
    data = _base(tag, accent, icon)
    data.update({"critical_text": short_text, "progress": 1, "progress_max": 1})
    return {"title": title, "message": message, "data": data}


def clear_payload(tag: str) -> dict[str, Any]:
    """Tar bort aktiviteten från låsskärmen."""
    return {"message": CLEAR_MESSAGE, "data": {"tag": tag}}
