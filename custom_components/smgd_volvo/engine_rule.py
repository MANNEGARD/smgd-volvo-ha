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

    * Bara en övergång till "kör" räknas – inte en motor som redan rapporterades som igång.
    * Har bilen en tidsstämpel för statusen måste den vara efter förvärmningens start, så att en
      gammal rapport (till exempel från körningen innan bilen parkerades) aldrig stänger av den.
    """
    if (current or "").upper() != RUNNING or (previous or "").upper() == RUNNING:
        return False
    if reported_at is not None and climatization_started_at is not None:
        return reported_at > climatization_started_at
    return True
