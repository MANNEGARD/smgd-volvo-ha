# smgd-volvo-ha

Vad: Home Assistant custom-integration för Volvo (domän `smgd_volvo`), som alternativ till den inbyggda
integrationen. Bygger på Volvos officiella utvecklar-API (`volvocarsapi`).
Stack: Python (Home Assistant custom component), installeras via HACS.

## Regler
- All kod stannar i detta repo om inget annat uttryckligen krävs.
- Auth: OAuth2/PKCE, serverval utifrån Client ID.
- Hemligheter aldrig i Git eller loggar. Client ID, Client Secret och API-nyckel anges i konfigurationsflödet.
- Integrationsdomänen `smgd_volvo` byts aldrig.

## Status (2026-11-29)

**Det här är repot för integrationen.** Koden låg tidigare även i `MANNEGARD/ha-smgd-volvo`; den slogs ihop hit
2026-11-29 med historiken bevarad. `ha-smgd-volvo` arkiveras när HACS pekar hit.

**Byggt:** auth, API-lager, datahämtning (flera bilar, anropsintervall anpassade till dygnskvoten),
`manifest.json`, `__init__.py`, `config_flow.py`, reglagen som switchar med optimistisk timer, livenotiser med
nedräkning, tjänster för Siri Shortcuts, översättningar (sv/en). Version 0.1.4.

**Kontrollerat:** integrationen laddar i Home Assistant (0.1.0). Det finns inga automatiska tester i repot.

**Utgåvor:** HACS läser versionen ur GitHubs utgåvor (tagg `v<version>` mot `main`), så varje ny version behöver både
ett höjt nummer i `manifest.json` och en utgåva. Taggen `v0.1.3` här pekar på en äldre kod (den skapades innan 0.1.2 och
0.1.3 från `ha-smgd-volvo` hade slagits ihop hit); 0.1.4 har samma kod som 0.1.3 därifrån och är den första riktiga
utgåvan i det här repot. Flytta aldrig en publicerad tagg – höj numret i stället.

**Att göra:**
- README sa `volvocarsapi==0.6.0`, manifestet `>=0.5.0`. README följer nu manifestet; lås en version när den är provad.
- Tester.

**Krav att hålla:**
- Entitetsnamnen ska matcha den inbyggda Volvo-integrationen.
- Switchen/reglaget ska **stanna på medan värmaren går**; om starten misslyckas får notisen/reglaget
  inte ligga kvar och räkna ner felaktigt.
- Stöd för flera bilar, med livenotiser valbara per bil.

**Olöst (API-begränsning):** Volvos officiella API saknar klimatstatus → "är värmaren igång just nu?"
kan inte bekräftas för klimat/bränslevärmare.
