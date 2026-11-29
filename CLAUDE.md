# smgd-volvo-ha

Vad: Egen Home Assistant custom-integration för Volvo (domän `smgd_volvo`), som ersättning för
den inbyggda integrationen.
Stack: Python (Home Assistant custom component).

## Regler
- Se globala `~/.claude/CLAUDE.md`. All kod stannar i detta repo om inget annat uttryckligen krävs.
- Auth-mönstret återanvänds från DriveLog (OAuth/PKCE, serverval utifrån Client ID).
- Hemligheter aldrig i Git, frontend eller loggar.

## Status (2026-11-29)

**Koden är samlad här.** Den kompletta integrationen låg i `MANNEGARD/ha-smgd-volvo` och slogs ihop hit 2026-11-29 med
historiken bevarad (smgd-infrastructure `docs/cloud/revision.md` R-04).

**Två repon finns fortfarande, av ett skäl:** det här repot är **privat**, `ha-smgd-volvo` är **publikt**. HACS kan bara
läsa publika repon, så Home Assistant hämtar integrationen från `ha-smgd-volvo`. Arkivera eller radera därför inte
`ha-smgd-volvo` förrän HACS pekar på något annat. Ägaren väljer:
1. **Gör det här repot publikt** och lägg in det i HACS i stället (namnet följer standarden `smgd-<produkt>-ha`); arkivera
   sedan `ha-smgd-volvo`. Kontrollerat 2026-11-29 före ett sådant byte: `validate_files.py` 0 fynd, och inga nycklar
   eller tokens i historiken (sökning efter vanliga mönster, 0 träffar).
2. **Behåll uppdelningen** privat källa (här) och publik distribution (`ha-smgd-volvo`), som för DriveLog. Då ska varje
   ändring här också föras dit.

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
