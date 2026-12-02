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
nedräkning, tjänster för Siri Shortcuts, genvägsadresser (webhook) för Apple Watch, översättningar (sv/en).
Version 0.1.10.

**Kontrollerat:** integrationen laddar i Home Assistant (0.1.0 hos ägaren). Sedan 0.1.5 finns tester i `tests/`:
- Fristående (körs av utgåveflödet, `pytest`): notisdatat (`live_payload.py`), valet av bil (`selection.py`) och
  genvägsadressernas tolkning och svar (`shortcut_actions.py`). Modulerna importerar inget från Home Assistant just för
  att kunna provas så. Webhookens hanterare (`shortcuts.py`) är provad mot HA:s `MockRequest` (så kommer anrop via
  Nabu Casa): start, växla, egen tid, avvisat kommando, okänd åtgärd. 0.1.7 läste `request.can_read_body`, som
  `MockRequest` saknar – hanteraren kraschade, HA svarade tomt "OK" och ingenting startade. Läs alltid kroppen med
  `await request.text()`. Alternativsteget är inte provat i en HA-instans.
- I en riktig Home Assistant-instans med en låtsasbil (`tests/test_switch_ha.py`, körs lokalt med
  `pip install pytest-homeassistant-custom-component volvocarsapi`): start, misslyckad start, inga pushar under
  nedräkningen, rubrik med flera bilar, stopp,
  misslyckat stopp, Stoppa-knappen, tiden ute, städning efteråt, återställning efter omstart.
- **Inte provat:** hur Live Activityn faktiskt ser ut på en iPhone och Apple Watch, och kommandona mot en riktig bil.
- Testpaketet för Home Assistant går inte att installera på ägarens Windows-dator (beroenden utan färdiga paket för
  Python 3.14). `test_switch_ha.py` har därför inte körts för 0.1.7; kör det i Linux/WSL eller i CI.

**Live Activity-fälten** följer companion-appens dokumentation
(https://companion.home-assistant.io/docs/notifications/live-activities). Testet `test_only_documented_fields_are_sent`
har listan över dokumenterade fält – lägg inte till fält som inte står där. Dokumentationen nämner inte Apple Watch,
så hur fälten ritas är kontrollerat i appens källkod (`home-assistant/iOS`, utgåvan 2026.10.3,
`Sources/Extensions/Widgets/LiveActivity/`). Det som styr (beslut 2026-11-29, 0.1.7):
1. **Apple Watch** (Smart Stack, `HALiveActivityCompactView`) visar rubrik + meddelande, `critical_text` uppe till
   höger och nedräkningen med stapel under. Skickas `progress` visar klockan i stället bara en stillastående stapel
   och procent – **ingen nedräkning**. Därför skickas inte `progress` medan nedräkningen går; appen ritar då
   nedräkningens egen stapel som töms av sig själv, och inga periodiska uppdateringar behövs (0.1.4–0.1.6 skickade
   `progress` = återstående sekunder med `decreasing`, vilket dessutom fick stapeln att fyllas i stället för tömmas).
2. **`critical_text` = sluttiden** under nedräkningen. Appen prövar `chronometer` före `critical_text` i Dynamic
   Islands kompakta läge (`HACompactTrailingView`, även smal ö), så nedräkningen står kvar där. Dokumentationen
   påstår motsatsen ("critical_text always shows") – källkoden vinner, men det är inte provat på en riktig telefon.
3. **Knappar:** appens Live Activity har inget fält för knappar och ritar inga (varken låsskärm, Dynamic Island eller
   klocka; bekräftat av ägaren 2026-11-29). `actions` (Stoppa) skickas ändå eftersom Android visar dem – lova inte
   en knapp på iPhone.
4. **Rubriken** är kort för klockans smala rad: bara funktionen ("Förvärmning"), plus modellen när kontot har flera
   bilar. Meddelandet är bilens namn (syns på klockan; på låsskärmen ersätts det av nedräkningen).

**Motorn startar → förvärmningen av (ägarens önskemål 2026-11-29, 0.1.9):** när `engineStatus` slår om till `RUNNING`
medan förvärmningsreglaget är på slås det av lokalt och livenotisen tas bort, utan stoppkommando (`engine_rule.py`,
fristående testad; kopplingen i `switch.py` lyssnar på den medelsnabba koordinatorn och prövar även direkt när
reglaget läggs till). Bilens tidsstämpel för "kör" avgör: efter förvärmningens start → av, före → ignoreras. Utan
tidsstämpel krävs en sedd övergång. (0.1.9 krävde alltid en sedd övergång och slog därför aldrig till hos ägaren, se
omladdningen nedan.) Motorstartsreglaget påverkas inte.

**Livenotisen vid motorstart (0.1.11):** `clear_notification` tar INTE bort en Live Activity när companion-appen
ligger i bakgrunden – verifierat på ägarens iPhone (app 2026.10.3): borttagning kräver att appen väcks, eller att
HA-core har en push-token för aktiviteten och skickar ett server-side *end* (core 2026.11.3 kan det, men appen
rapporterar ingen token – `.storage/mobile_app` `live_activity_tokens` är tom, ingen `live_activity_token`-webhook i
loggen). En *uppdatering* av kortet går däremot fram i bakgrunden. Därför skickar `_cancel_notification` i `switch.py`
först en avslutande uppdatering (stoppad nedräkning, "Avbruten") och försöker sedan ta bort kortet. Nedräkningen slutar
genast visas felaktigt; full borttagning sker först när token-vägen fungerar (trolig fix: uppdatera companion-appen).
Expiry-vägen (`_finish_notification`) har samma begränsning för själva borttagningen.

**Ingen omladdning när token förnyas (0.1.10):** token sparas i posten vid varje förnyelse, ofta var fjärde minut
(Volvos access token kan gälla fem minuter). Till och med 0.1.9 laddade uppdateringslyssnaren om hela integrationen
vid varje ändring av posten – entiteterna blev otillgängliga var fjärde minut och allt hämtades på nytt från Volvo.
Nu jämförs `reload_key()` (alternativ, valda bilar, genvägsadress) och omladdning sker bara när den ändrats. Lägg till
nya fält i `reload_key()` om de kräver omladdning; lägg aldrig till token. Inte provat mot bilen –
om förvärmningen i sig skulle få bilen att rapportera "kör" slår reglaget av direkt; säg till i så fall.

**Apple Watch och genvägar (beslut 2026-11-29, 0.1.7):** HA-appens genvägsåtgärder (t.ex. *Control switch*) slår upp
entiteten i appens lokala lista (`IntentSwitchEntity`/`ControlEntityProvider` i `home-assistant/iOS`); på klockan finns
den inte, så Genvägar frågar efter entiteten igen. Integrationen har därför en hemlig webhook per post
(`entry.data["webhook_id"]`, `shortcuts.py`) som anropas med Genvägars inbyggda "Hämta innehåll från URL", som går på
klockan. Bara POST (en länkförhandsvisning får inte starta bilen), `local_only=False` (ska gå från klockan på stan),
molnadress via Nabu Casa om abonnemang finns. Adresserna visas och byts under Konfigurera → Genvägar. Alternativ utan
genväg: lägg till switch-entiteten i HA-appens objektlista för klockan (`MagicItem`, entiteter som kan slås av/på).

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
