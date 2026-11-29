"""Genvägsadresser (webhook) för Apple Watch och Siri – tolkning och svarstexter.

Varför: Home Assistant-appens genvägsåtgärder (t.ex. "Control switch") slår upp entiteten i appens
lokala lista. När genvägen körs på Apple Watch finns den inte där, så Genvägar ber om entiteten på
nytt. Genvägars inbyggda "Hämta innehåll från URL" fungerar däremot på klockan utan någon app, så
integrationen tar emot ett anrop på en hemlig adress i stället.

Modulen importerar ingenting från Home Assistant, så att den kan provas fristående
(``tests/test_shortcut_actions.py``). Själva webhooken finns i ``shortcuts.py``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import json
from typing import Any
from urllib.parse import urlencode

OP_START = "start"
OP_STOP = "stop"
OP_TOGGLE = "toggle"

# action-parametern → (reglagets nyckel, åtgärd)
ACTIONS: dict[str, tuple[str, str]] = {
    "start_climatization": ("climatization", OP_START),
    "stop_climatization": ("climatization", OP_STOP),
    "toggle_climatization": ("climatization", OP_TOGGLE),
    "start_engine": ("engine", OP_START),
    "stop_engine": ("engine", OP_STOP),
    "toggle_engine": ("engine", OP_TOGGLE),
}

FEATURE_NAMES = {"climatization": "Förvärmningen", "engine": "Motorvärmaren"}
LABELS = {OP_TOGGLE: "Växla (på/av)", OP_START: "Starta", OP_STOP: "Stoppa"}

MIN_MINUTES = 1
MAX_MINUTES = 60


class ShortcutError(Exception):
    """Anropet kan inte utföras. ``message`` läses upp av Siri; ``status`` är HTTP-koden."""

    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


@dataclass(frozen=True)
class ShortcutRequest:
    switch_key: str
    op: str
    vin: str | None
    minutes: int | None


def _first(value: Any) -> Any:
    if isinstance(value, (list, tuple)):
        return value[0] if value else None
    return value


def parse_body(text: str | None) -> dict[str, Any] | None:
    """JSON-kroppen som en ordbok. Tom kropp, ``{}`` eller annat än ett JSON-objekt ger None/tomt.

    Genvägar skickar ofta en tom kropp eller ``{}`` (Text i begäran: JSON utan fält); adressens
    parametrar räcker då.
    """
    if not text or not text.strip():
        return None
    try:
        data = json.loads(text)
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def parse_request(query: Mapping[str, Any], body: Mapping[str, Any] | None = None) -> ShortcutRequest:
    """Läs ``action``, ``vin`` och ``minutes`` ur adressen och/eller en JSON-kropp (kroppen vinner)."""
    params: dict[str, Any] = {k: _first(v) for k, v in query.items()}
    if body:
        params.update({k: v for k, v in body.items() if v not in (None, "")})

    action = str(params.get("action") or "").strip().lower()
    if action not in ACTIONS:
        raise ShortcutError(
            "Okänd åtgärd. Använd action=" + ", ".join(sorted(ACTIONS)) + "."
        )
    switch_key, op = ACTIONS[action]

    vin_raw = params.get("vin")
    vin = str(vin_raw).strip().upper() if vin_raw else None

    minutes: int | None = None
    if params.get("minutes") not in (None, ""):
        try:
            minutes = int(float(str(params["minutes"]).replace(",", ".")))
        except ValueError as err:
            raise ShortcutError("Minuter måste vara ett heltal.") from err
        if not MIN_MINUTES <= minutes <= MAX_MINUTES:
            raise ShortcutError(f"Minuter måste vara mellan {MIN_MINUTES} och {MAX_MINUTES}.")
        if op == OP_STOP:
            minutes = None

    return ShortcutRequest(switch_key=switch_key, op=op, vin=vin, minutes=minutes)


def resolve_op(op: str, is_on: bool) -> str:
    """Växla blir start eller stopp beroende på reglagets läge."""
    if op == OP_TOGGLE:
        return OP_STOP if is_on else OP_START
    return op


def success_message(switch_key: str, op: str, end_clock: str | None) -> str:
    feature = FEATURE_NAMES.get(switch_key, "Funktionen")
    if op == OP_START:
        return f"{feature} är startad. Klar {end_clock}." if end_clock else f"{feature} är startad."
    return f"{feature} är stoppad."


def selection_message(key: str, cars: list[str]) -> str:
    """Svar när anropet inte pekar ut en bil (felnycklarna från ``selection.py``)."""
    listed = ", ".join(cars) if cars else "inga"
    if key == "vin_required":
        return f"Du har flera bilar. Lägg till vin i adressen. Bilar: {listed}."
    return f"Ingen bil med den funktionen. Bilar: {listed}."


def shortcut_url(base_url: str, action: str, vin: str | None = None) -> str:
    """Färdig adress för en genväg. ``vin`` tas med bara när kontot har flera bilar."""
    params = {"action": action}
    if vin:
        params["vin"] = vin
    return f"{base_url}?{urlencode(params)}"
