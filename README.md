# SMGD Volvo – Home Assistant-integration

Egen Home Assistant custom-integration för Volvo (domän `smgd_volvo`), tänkt som ersättning
för den inbyggda integrationen.

Bygger på Volvos **officiella** utvecklar-API (`volvocarsapi`), men med:

- **Flera bilar i samma konfigurationspost**, alla på samma Volvo-konto och token (delat lås),
  med anropsintervall som glesas ut så att dagskvoten (10 000/dygn) håller.
- **Robust auth** (OAuth2/PKCE, serverval utifrån Client ID som i DriveLog): tillfälliga fel
  (nätverk/timeout/5xx/429/401/403) tolkas aldrig som ogiltig inloggning.
- **Förvärmning och motorstart som toggle-switchar** (inte knappar) med optimistisk timer och
  **Live Activities-nedräkning** på telefonen (chronometer + sluttid) samt en Stoppa-knapp.
- **Återstående-tid-sensorer** per bil för förvärmning och motorstart.
- Entitets-id matchar den inbyggda Volvo-integrationen.

## Ärlig begränsning: klimatstatus
Volvos **officiella** API saknar klimatstatus, så "går förvärmningen just nu?" kan inte bekräftas –
switchen är därför *optimistisk* (visar osäkerheten som attribut). Klimatstatus finns bara på Volvos
**privata** connected-car-kanal (gRPC/MQTT mot `gw.consumer.api.volvocars.com`, kräver
app-autentisering). Se separat utredning; detta är under utvärdering och ingår **inte** i den
fungerande integrationen.

## Installation
Kopiera `custom_components/smgd_volvo/` till Home Assistants `config/custom_components/` och starta om.
Lägg till integrationen under Inställningar → Enheter & tjänster. Du behöver Client ID, Client Secret
och API-nyckel från en egen app på developer.volvocars.com.

## Krav
- Home Assistant med `volvocarsapi==0.6.0` (installeras automatiskt via manifestets requirements).
- Live Activities kräver companion-app 2026.9.0+, HA Core 2026.7.0+ och iOS 17.2+.
