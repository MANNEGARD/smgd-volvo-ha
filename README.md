# SMGD Volvo – Home Assistant-integration

En Home Assistant custom-integration för Volvo (domän `smgd_volvo`), byggd på Volvos **officiella**
utvecklar-API (`volvocarsapi`). Tänkt som ett alternativ till den inbyggda Volvo-integrationen med:

- **Flera bilar i samma konfigurationspost**, alla på samma Volvo-konto och token (delat lås),
  med anropsintervall som glesas ut så att dygnskvoten håller.
- **Robust auth** (OAuth2/PKCE, serverval utifrån Client ID): tillfälliga fel
  (nätverk/timeout/5xx/429/401/403) tolkas aldrig som ogiltig inloggning.
- **Förvärmning och motorstart som toggle-switchar** (inte knappar) med optimistisk timer och
  **Live Activities-nedräkning** på telefonen och klockan (chronometer + sluttid). På Android har notisen dessutom en
  Stoppa-knapp; på iPhone visar Home Assistant-appen inga knappar i Live Activities (se nedan).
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

## Apple Watch

Det finns två sätt, och båda fungerar utan att klockan frågar efter entiteten.

**1. Direkt i Home Assistants klockapp (enklast)**
I Home Assistant-appen på iPhone: Inställningar → Apple Watch → lägg till ett objekt → välj entiteten
**Förvärmning** (och/eller **Motorvärmare**) för bilen. Reglaget kan sedan slås på och av i klockappen. Någon
`input_boolean` behövs inte. Menyernas namn kan vara översatta i din app.

**2. Genväg med "Hämta innehåll från URL" (för Siri och urtavlan på klockan)**
Home Assistant-appens genvägsåtgärder (t.ex. *Control switch*) slår upp entiteten i appens lokala lista. När genvägen
körs på klockan finns den inte där, så klockan ber dig välja entitet igen. Därför har integrationen egna hemliga
adresser som Genvägars inbyggda åtgärd kan anropa, och den åtgärden fungerar på klockan utan någon app:

1. Inställningar → Enheter & tjänster → SMGD Volvo → **Konfigurera** → **Genvägar för Apple Watch och Siri**. Där
   står adresserna, till exempel `…/api/webhook/<id>?action=toggle_climatization`.
2. Genvägar → **+** → åtgärden **Hämta innehåll från URL**. Klistra in adressen och välj metod **POST**.
3. Lägg gärna till **Visa resultat** (eller **Tala text**), så får du svaret, t.ex. "Förvärmningen är startad. Klar
   07:42." Misslyckas starten säger svaret det.
4. Öppna genvägens detaljer och slå på **Visa på Apple Watch**. Döp den till det du vill säga till Siri.

Åtgärderna är `toggle_`, `start_` och `stop_` följt av `climatization` eller `engine`. `minutes=20` sätter en egen tid
vid start. Har du flera bilar står `vin` med i adresserna som visas.

Adressen fungerar även utanför hemnätet om Home Assistant nås utifrån (Nabu Casa eller egen extern adress). Bara POST
tas emot, så en länkförhandsvisning kan inte starta bilen. Håll adresserna hemliga; i samma steg kan du skapa nya, och
då slutar de gamla fungera.

## Siri: "Hej Siri, starta värmaren"

Genvägen görs i appen **Genvägar** på iPhone, med åtgärder från Home Assistant-appen. Åtgärdernas namn kan vara
översatta i din app.

**Enklast (iOS 18 eller senare): reglaget**
1. Genvägar → **+** → **Lägg till åtgärd** → sök på Home Assistant → **Control switch**.
2. Välj reglaget **Förvärmning** för bilen och läget **På**.
3. Döp genvägen till det du vill säga, t.ex. *Starta värmaren*. Säg sedan "Hej Siri, starta värmaren".

Reglaget använder tiden som är inställd för bilen (Inställningar → Enheter & tjänster → SMGD Volvo → Konfigurera).
Den här genvägen frågar efter entiteten igen om den körs på Apple Watch; använd då en genvägsadress (se ovan).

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
- **När motorn startar** medan förvärmningen går (bilens motorstatus slår om till "kör") slås reglaget av och
  livenotisen tas bort, eftersom Volvo då avbryter förvärmningen. Inget stoppkommando skickas. Motorstatusen hämtas
  ungefär varannan minut, så det kan dröja ett par minuter innan reglaget slår av.
- **När tiden är ute** visas "Klar" i grönt i tio minuter. Sedan tas aktiviteten bort från låsskärmen.
- **Knappar:** Home Assistant-appen för iPhone ritar inga knappar i Live Activities (kontrollerat i appens källkod,
  utgåvan 2026.10.3), så Stoppa-knappen syns bara på Android. Stoppa på iPhone med reglaget, klockappen eller en
  genvägsadress (`stop_climatization`/`toggle_climatization`).
- **Stoppar du i förväg** (reglaget, en genväg eller knappen Stoppa på Android) tas aktiviteten bort direkt. Tog bilen inte emot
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
