# SMGD Volvo – Home Assistant-integration

Egen Home Assistant custom-integration för Volvo (domän `smgd_volvo`), tänkt som ersättning
för den inbyggda integrationen.

**Status: halvbyggd.** Koden i `custom_components/smgd_volvo/` innehåller auth, API-lager och
datahämtning, men `manifest.json`, `__init__.py` och `config_flow.py` saknas ännu, så
integrationen laddar **inte** i Home Assistant i nuläget. Se `CLAUDE.md` för vad som är klart,
vad som återstår och kraven.

## Installation (när den är komplett)
Kopiera `custom_components/smgd_volvo/` till Home Assistants `config/custom_components/`.
