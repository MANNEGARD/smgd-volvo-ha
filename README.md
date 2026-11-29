# SMGD Volvo – Home Assistant-integration

En Home Assistant custom-integration för Volvo (domän `smgd_volvo`), byggd på Volvos **officiella**
utvecklar-API (`volvocarsapi`). Tänkt som ett alternativ till den inbyggda Volvo-integrationen med:

- **Flera bilar i samma konfigurationspost**, alla på samma Volvo-konto och token (delat lås),
  med anropsintervall som glesas ut så att dygnskvoten håller.
- **Robust auth** (OAuth2/PKCE, serverval utifrån Client ID): tillfälliga fel
  (nätverk/timeout/5xx/429/401/403) tolkas aldrig som ogiltig inloggning.
- **Förvärmning och motorstart som toggle-switchar** (inte knappar) med optimistisk timer och
  **Live Activities-nedräkning** på telefonen (chronometer + sluttid) samt en Stoppa-knapp.
- **Återstående-tid-sensorer** per bil för förvärmning och motorstart.
- **Siri Shortcuts-tjänster** för att starta/stoppa värmaren och motorn med rösten.
- Entitets-id matchar den inbyggda Volvo-integrationen.

## Installation (HACS)
1. HACS → ⋮ → **Custom repositories** → lägg till detta repo med kategori **Integration**.
2. Installera **SMGD Volvo** och starta om Home Assistant.
3. Inställningar → Enheter & tjänster → **Lägg till integration** → "SMGD Volvo".

Du behöver **Client ID**, **Client Secret** och **API-nyckel** från en egen app på
[developer.volvocars.com](https://developer.volvocars.com). I konfigurationsflödet loggar du in med
ditt Volvo ID och väljer vilka bilar som ska läggas till.

## Manuell installation
Kopiera `custom_components/smgd_volvo/` till Home Assistants `config/custom_components/` och starta om.

## Siri: "Hej Siri, starta värmaren"

Genvägen görs i appen **Genvägar** på iPhone, med åtgärder från Home Assistant-appen. Åtgärdernas namn kan vara
översatta i din app.

**Enklast (iOS 18 eller senare): reglaget**
1. Genvägar → **+** → **Lägg till åtgärd** → sök på Home Assistant → **Control switch**.
2. Välj reglaget **Förvärmning** för bilen och läget **På**.
3. Döp genvägen till det du vill säga, t.ex. *Starta värmaren*. Säg sedan "Hej Siri, starta värmaren".

Reglaget använder tiden som är inställd för bilen (Inställningar → Enheter & tjänster → SMGD Volvo → Konfigurera).

**Med egen tid (iOS 17 eller senare): åtgärden**
1. Genvägar → **+** → **Lägg till åtgärd** → **Perform action**.
2. Välj servern och åtgärden `smgd_volvo.start_climatization`.
3. Under **Action data** skriver du JSON, t.ex. `{"minutes": 20}`.

Åtgärderna är `smgd_volvo.start_climatization`, `stop_climatization`, `start_engine` och `stop_engine`. Fälten `minutes`
och `vin` är valfria **om du har en bil**. Har du flera bilar måste `vin` anges, t.ex.
`{"vin": "YV1…", "minutes": 20}` – annars startas ingenting, och felmeddelandet räknar upp bilarna. (Till och med
0.1.4 startade ett anrop utan `vin` alla bilar.)

Misslyckas starten säger genvägen ifrån, och varken reglaget eller nedräkningen startar.

## Live Activity på låsskärmen och i Dynamic Island

När förvärmningen eller motorn startar visas en nedräkning på de telefoner som är valda för bilen (Konfigurera →
notismål):

- **Låsskärmen:** rubriken "Förvärmning", en nedräkning som tickar på telefonen, sluttiden uppe till höger och en
  stapel som töms. Förvärmning är blå, motorvärmare bärnstensfärgad. Har du flera bilar står modellen i rubriken
  ("Förvärmning · XC60").
- **Dynamic Island:** ikonen och nedräkningen.
- **Apple Watch** (Smart Stack, watchOS 11/iOS 18 eller senare): rubriken, bilens namn, sluttiden uppe till höger och
  nedräkningen med en stapel som töms.
- **Inga uppdateringar behövs:** nedräkningen och stapeln går på telefonen och klockan mot en fast sluttid. Bara start,
  "Klar" och borttagning skickas, så iOS har inget att strypa.
- **När tiden är ute** visas "Klar" i grönt i tio minuter. Sedan tas aktiviteten bort från låsskärmen.
- **Stoppar du i förväg** (reglaget eller knappen Stoppa i notisen) tas aktiviteten bort direkt. Tog bilen inte emot
  stoppet visas ett fel; reglaget slås ändå av, eftersom Volvos API inte kan bekräfta läget.

Utseendet (typsnitt, placering) bestäms av Home Assistant-appen. Integrationen styr text, färger, ikon, nedräkning och
stapel.

## Känd begränsning
Volvos officiella API saknar klimatstatus, så "går förvärmningen just nu?" kan inte bekräftas.
Switchen är därför **optimistisk**: den visas som på under den inställda tiden och osäkerheten
redovisas som ett attribut.

## Krav
- Home Assistant (`volvocarsapi` 0.5.0 eller senare installeras automatiskt via manifestets requirements).
- Live Activities kräver companion-app 2026.9.0+, HA Core 2026.7.0+ och iOS 17.2+.
- Siri Shortcuts kräver HA-companion-appen på iOS.

## Licens & erkännande
Apache-2.0. Entitetsstruktur och fältdefinitioner är härledda från den officiella
Volvo-integrationen i [home-assistant/core](https://github.com/home-assistant/core) (Apache-2.0).
