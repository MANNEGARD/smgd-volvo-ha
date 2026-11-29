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

## Siri Shortcuts ("Hej Siri, starta värmaren")
Integrationen exponerar tjänster: `smgd_volvo.start_climatization`, `stop_climatization`,
`start_engine`, `stop_engine` (valfria fält: `vin`, `minutes`).

1. I HA-companion-appen på iPhone: **Inställningar → Siri Shortcuts** (eller appen Genvägar →
   "Utför åtgärd i Home Assistant").
2. Välj **SMGD Volvo: Starta förvärmning** (`smgd_volvo.start_climatization`), fyll ev. i `minutes`/`vin`.
3. Spela in frasen, t.ex. "starta värmaren".

Alternativt: exponera `switch.climatization` via **HomeKit Bridge** → "Hej Siri, slå på Förvärmning".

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
