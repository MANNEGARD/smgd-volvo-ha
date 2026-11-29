"""När motorn startar avbryts förvärmningen.

Volvo avbryter förvärmningen när bilen startas. Integrationen kan inte läsa förvärmningens läge, men
motorstatusen (``engineStatus`` = ``RUNNING``) kan den läsa. När den slår om till "kör" medan
förvärmningsreglaget är på slås reglaget av och livenotisen tas bort (ägarens önskemål 2026-11-29).

Modulen importerar ingenting från Home Assistant, så att den kan provas fristående
(``tests/test_engine_rule.py``).
"""

from __future__ import annotations

from datetime import datetime

RUNNING = "RUNNING"


def engine_started(
    previous: str | None,
    current: str | None,
    reported_at: datetime | None,
    climatization_started_at: datetime | None,
) -> bool:
    """Har motorn startat efter att förvärmningen startades?

    * Har bilen en tidsstämpel för "kör" avgör den: efter förvärmningens start betyder att motorn
      startade under förvärmningen, före betyder en gammal rapport (t.ex. från körningen innan bilen
      parkerades) som aldrig stänger av den. Det fungerar även när reglaget inte såg övergången, till
      exempel efter en omstart av Home Assistant.
    * Utan tidsstämpel räknas bara en övergång från ett känt läge som inte var "kör".
    """
    if (current or "").upper() != RUNNING:
        return False
    if reported_at is not None and climatization_started_at is not None:
        return reported_at > climatization_started_at
    return previous is not None and previous.upper() != RUNNING
