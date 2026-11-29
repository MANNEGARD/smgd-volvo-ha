"""Notisdata för Live Activities (iOS) och Live Updates (Android).

Modulen importerar ingenting från Home Assistant, så att den kan provas fristående
(``tests/test_live_payload.py``). Fälten följer companion-appens dokumentation
(https://companion.home-assistant.io/docs/notifications/live-activities). Hur fälten ritas har
kontrollerats i appens källkod (home-assistant/iOS, utgåvan 2026.10.3,
``Sources/Extensions/Widgets/LiveActivity/``), eftersom dokumentationen inte nämner Apple Watch:

* ``live_update`` + ``tag`` startar aktiviteten; samma ``tag`` uppdaterar den på plats.
* ``chronometer`` + ``when`` ger en nedräkning som tickar på enheten utan fler pushar. ``when`` är
  sluttiden som Unix-tid. Utan ``progress`` ritar appen dessutom en egen stapel för nedräkningen som
  töms av sig själv (``HAActivityTimerProgressBar``) – på låsskärmen, på Apple Watch och som ring i
  en smal Dynamic Island.
* **Apple Watch** (Smart Stack, ``HALiveActivityCompactView``): rubrik och meddelande på var sin rad,
  ``critical_text`` uppe till höger och under dem nedräkningen med stapel. Men skickas ``progress``
  visar klockan BARA en stillastående stapel och procent – ingen nedräkning. Därför skickas inte
  ``progress`` medan nedräkningen går (0.1.4–0.1.6 gjorde det).
* ``critical_text`` = sluttiden. Appen visar nedräkningen före ``critical_text`` i Dynamic Islands
  kompakta läge (``HACompactTrailingView``: ``chronometer`` prövas först, även i smal ö), så
  nedräkningen står kvar där. På låsskärmen och klockan hamnar sluttiden uppe till höger.
  (Dokumentationen påstår att ``critical_text`` alltid visas i kompakt läge; källkoden säger annat.)
* På låsskärmen ersätter nedräkningen meddelanderaden. Det som ska synas hela tiden (vilken funktion
  det gäller) står därför i rubriken. Klockan visar rubriken på en rad – håll den kort.
* ``relevance_score`` måste skickas med varje uppdatering.
* ``alert_once`` (Android): ljud/vibration bara en gång.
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
    short_text: str,
    action_id: str | None = None,
    stop_title: str = "Stoppa",
) -> dict[str, Any]:
    """Startar en nedräkning. Den tickar och dess stapel töms på enheten – inga uppdateringar behövs."""
    data = _base(tag, accent, icon)
    data.update(
        {
            "chronometer": True,
            "when": int(end_timestamp),
            "critical_text": short_text,
        }
    )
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
