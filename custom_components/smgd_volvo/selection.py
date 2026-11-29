"""Val av bil för ett tjänsteanrop (start/stopp av förvärmning och motor).

Modulen importerar ingenting från Home Assistant, så att den kan provas fristående
(``tests/test_selection.py``).
"""

from __future__ import annotations

from typing import TypeVar

T = TypeVar("T")

# Felnycklar (översätts under "exceptions" i translations/*.json).
ERROR_NO_SWITCH = "no_switch"
ERROR_VIN_REQUIRED = "vin_required"


class SelectionError(Exception):
    """Anropet pekar inte ut en bil. ``key`` är felnyckeln, ``vins`` de bilar som finns."""

    def __init__(self, key: str, vins: list[str]) -> None:
        super().__init__(key)
        self.key = key
        self.vins = vins


def normalize_vin(value: object) -> str:
    """VIN som det jämförs: utan blanksteg, versaler. Tomt om inget angavs."""
    return str(value).strip().upper() if value else ""


def pick(available: dict[str, T], vin: object = None) -> list[T]:
    """Välj reglage bland ``available`` (VIN → reglage).

    * Med VIN: just den bilen.
    * Utan VIN och en bil: den bilen.
    * Utan VIN och flera bilar: fel. Förut startade ett anrop utan VIN förvärmning eller motor på
      ALLA bilar, vilket är lätt att göra av misstag från en genväg.
    """
    by_vin = {normalize_vin(k): v for k, v in available.items()}
    vins = sorted(by_vin)
    wanted = normalize_vin(vin)
    if not by_vin:
        raise SelectionError(ERROR_NO_SWITCH, vins)
    if wanted:
        if wanted not in by_vin:
            raise SelectionError(ERROR_NO_SWITCH, vins)
        return [by_vin[wanted]]
    if len(by_vin) > 1:
        raise SelectionError(ERROR_VIN_REQUIRED, vins)
    return list(by_vin.values())
