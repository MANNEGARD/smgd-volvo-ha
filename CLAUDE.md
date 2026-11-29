# smgd-volvo-ha

Vad: Egen Home Assistant custom-integration för Volvo (domän `smgd_volvo`), som ersättning för
den inbyggda integrationen.
Stack: Python (Home Assistant custom component).

## Regler
- Se globala `~/.claude/CLAUDE.md`. All kod stannar i detta repo om inget annat uttryckligen krävs.
- Auth-mönstret återanvänds från DriveLog (OAuth/PKCE, serverval utifrån Client ID).
- Hemligheter aldrig i Git, frontend eller loggar.

## Status (2026-11-28 – flyttad hit från lös mapp `C:\Claude Code\smgd-volvo-ha`)

**Klart:** auth (OAuth/PKCE som DriveLog), API-lager, datahämtning (flera bilar, dagskvot
10 000 anrop).

**Ej byggt ännu:**
- `manifest.json`, `__init__.py`, `config_flow.py` (inloggningsformulär) – integrationen laddar
  inte i HA förrän dessa finns.
- Reglagen som **toggle, inte knapp** (`button.py` finns; ska bli toggle/switch).
- Livenotiser med nedräkning för bränslevärmare och för motorstart ("starta").

**Krav att hålla:**
- Entitetsnamnen ska matcha den inbyggda Volvo-integrationen.
- Switchen/reglaget ska **stanna på medan värmaren går**; om starten misslyckas får notisen/reglaget
  inte ligga kvar och räkna ner felaktigt.
- Stöd för flera bilar, med livenotiser valbara per bil.

**Olöst (API-begränsning):** Volvos officiella API saknar klimatstatus → "är värmaren igång just nu?"
kan inte bekräftas för klimat/bränslevärmare via det officiella API:t.

## Beslutsändring (2026-11-28): reverse engineering återupptaget
Tidigare beslut ("reverse engineering av Volvos app/inofficiella API är nedlagt") är **upphävt av
ägaren 2026-11-28**. Ägaren valde uttryckligen "undersök + bygg" efter att ha fått riskerna
redovisade (Volvos ToS, inofficiella endpoints kan brytas/spärras, blandar officiellt + inofficiellt,
skörare underhåll). Syfte: hitta hur Volvos egen app hämtar **klimatstatus** så att "går värmaren
just nu?" kan besvaras på riktigt i stället för enbart optimistiskt tillstånd.
Grundintegrationen byggs fortsatt på det officiella API:t; inofficiella endpoints läggs till som
komplement och redovisas ärligt (källa: dekompilerad `se.volvo.vcc`-APK).
