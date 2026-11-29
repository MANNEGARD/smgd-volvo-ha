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
nedräkning, tjänster för Siri Shortcuts, översättningar (sv/en). Version 0.1.6.

**Kontrollerat:** integrationen laddar i Home Assistant (0.1.0 hos ägaren). Sedan 0.1.5 finns tester i `tests/`:
- Fristående (körs av utgåveflödet, `pytest`): notisdatat (`live_payload.py`) och valet av bil (`selection.py`). De två
  modulerna importerar inget från Home Assistant just för att kunna provas så.
- I en riktig Home Assistant-instans med en låtsasbil (`tests/test_switch_ha.py`, körs lokalt med
  `pip install pytest-homeassistant-custom-component volvocarsapi`): start, misslyckad start, tysta uppdateringar, stopp,
  misslyckat stopp, Stoppa-knappen, tiden ute, städning efteråt, återställning efter omstart.
- **Inte provat:** hur Live Activityn faktiskt ser ut på en iPhone, och kommandona mot en riktig bil.

**Live Activity-fälten** följer companion-appens dokumentation
(https://companion.home-assistant.io/docs/notifications/live-activities). Testet `test_only_documented_fields_are_sent`
har listan över dokumenterade fält – lägg inte till fält som inte står där. Två saker ur dokumentationens diagram som
är lätta att få fel: (1) Dynamic Islands kompakta läge visar nedräkningen, men `critical_text` **ersätter** den – skicka
därför inte `critical_text` medan nedräkningen går (0.1.5 gjorde det; rättat i 0.1.6). (2) På låsskärmen ersätter
nedräkningen meddelanderaden, så funktionens namn står i rubriken.

**Utgåvor:** HACS läser versionen ur GitHubs utgåvor. Höj `version` i `manifest.json` på `main`, så skapar flödet
`.github/workflows/release.yml` utgåvan `v<version>` mot just den commiten. Flödet kontrollerar först Python-syntax,
JSON och att översättningarna inte innehåller `[%key:…%]` (översätts bara i Home Assistants egna integrationer) och att
sv/en har samma nycklar. En utgåva eller tagg som finns skrivs aldrig över – höj numret i stället. Taggen `v0.1.3` här
pekar på äldre kod (skapad för hand innan 0.1.2 och 0.1.3 från `ha-smgd-volvo` hade slagits ihop hit); 0.1.4 är den
första riktiga utgåvan i det här repot.

**Att göra:**
- README sa `volvocarsapi==0.6.0`, manifestet `>=0.5.0`. README följer nu manifestet; lås en version när den är provad.

**Krav att hålla:**
- Entitetsnamnen ska matcha den inbyggda Volvo-integrationen.
- Switchen/reglaget ska **stanna på medan värmaren går**; om starten misslyckas får notisen/reglaget
  inte ligga kvar och räkna ner felaktigt.
- Stöd för flera bilar, med livenotiser valbara per bil.

**Olöst (API-begränsning):** Volvos officiella API saknar klimatstatus → "är värmaren igång just nu?"
kan inte bekräftas för klimat/bränslevärmare.
