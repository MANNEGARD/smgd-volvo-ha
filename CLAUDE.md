# smgd-volvo-ha

Vad: Egen Home Assistant custom-integration för Volvo (domän `smgd_volvo`), som ersättning för
den inbyggda integrationen.
Stack: Python (Home Assistant custom component).

## Regler
- Se globala `~/.claude/CLAUDE.md`. All kod stannar i detta repo om inget annat uttryckligen krävs.
- Auth-mönstret återanvänds från DriveLog (OAuth/PKCE, serverval utifrån Client ID).
- Hemligheter aldrig i Git, frontend eller loggar.

## Status (2026-11-29)

**Det här är det enda repot för integrationen.** Den kompletta koden låg i `MANNEGARD/ha-smgd-volvo` och slogs ihop
hit 2026-11-29 med historiken bevarad (smgd-infrastructure `docs/cloud/revision.md` R-04). `ha-smgd-volvo` ska
arkiveras av ägaren när det här repot är på `main` och HACS pekar hit.

**Byggt:** auth (OAuth/PKCE som DriveLog), API-lager, datahämtning (flera bilar, dagskvot 10 000 anrop),
`manifest.json`, `__init__.py`, `config_flow.py`, reglagen som switchar med optimistisk timer, livenotiser med
nedräkning, tjänster för Siri Shortcuts, översättningar (sv/en). Version 0.1.0.

**Kontrollerat:** Home Assistant-inventeringen 2026-11-29 visar `smgd_volvo` 0.1.0 installerad med 156 entiteter
(smgd-infrastructure `docs/cloud/inventering-lokalt.md` §3.4), alltså laddar integrationen. Det finns inga
automatiska tester i repot.

**Att göra:**
- I ägarens Home Assistant finns också den inbyggda `volvo` med lika många entiteter: välj en (R-20).
- Kontrollera om integrationen och DriveLog använder samma Volvo-app (API-nyckel); då delar de på dygnskvoten.
- README sa `volvocarsapi==0.6.0`, manifestet `>=0.5.0`. README följer nu manifestet; lås en version när den är provad.

**Krav att hålla:**
- Entitetsnamnen ska matcha den inbyggda Volvo-integrationen.
- Switchen/reglaget ska **stanna på medan värmaren går**; om starten misslyckas får notisen/reglaget
  inte ligga kvar och räkna ner felaktigt.
- Stöd för flera bilar, med livenotiser valbara per bil.

**Olöst (API-begränsning):** Volvos officiella API saknar klimatstatus → "är värmaren igång just nu?"
kan inte bekräftas för klimat/bränslevärmare. Reverse engineering av Volvos app/inofficiella
API är nedlagt.
