"""Konstanter för SMGD Volvo."""

from typing import Final

from homeassistant.const import Platform

DOMAIN: Final = "smgd_volvo"
NAME: Final = "SMGD Volvo"
MANUFACTURER: Final = "Volvo"

# Den inbyggda integrationens domän – dess entiteter kan tas över med samma entitets-id.
CORE_DOMAIN: Final = "volvo"

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.DEVICE_TRACKER,
    Platform.LOCK,
    Platform.SENSOR,
    Platform.SWITCH,
]

API_NONE_VALUE: Final = "UNSPECIFIED"
DATA_BATTERY_CAPACITY: Final = "battery_capacity_kwh"

# Konfigurationspostens data
CONF_CLIENT_ID: Final = "client_id"
CONF_CLIENT_SECRET: Final = "client_secret"
CONF_API_KEY: Final = "api_key"
CONF_TOKEN: Final = "token"
CONF_VINS: Final = "vins"
CONF_WEBHOOK_ID: Final = "webhook_id"  # hemlig adress för genvägar (Apple Watch/Siri)

# Alternativ (per bil under options["vehicles"][vin])
OPT_VEHICLES: Final = "vehicles"
OPT_CLIMATIZATION_MINUTES: Final = "climatization_minutes"
OPT_ENGINE_MINUTES: Final = "engine_minutes"
OPT_LIVE_TARGETS: Final = "live_targets"  # notify-tjänster (mobile_app_*) som får livenotisen

DEFAULT_CLIMATIZATION_MINUTES: Final = 30
MIN_CLIMATIZATION_MINUTES: Final = 5
MAX_CLIMATIZATION_MINUTES: Final = 60
DEFAULT_ENGINE_MINUTES: Final = 15
MIN_ENGINE_MINUTES: Final = 1
MAX_ENGINE_MINUTES: Final = 15  # Volvos gräns för runtimeMinutes

# Volvos gränser: 10 000 anrop/dygn per API och app. Vi håller oss under den här budgeten
# genom att glesa ut hämtningarna när flera bilar delar samma app.
DAILY_CALL_BUDGET: Final = 8000

# Kommandon som räknas som lyckade
COMMAND_OK_STATUSES: Final = ("COMPLETED", "DELIVERED", "SUCCESS", "RUNNING")

# Tjänster (anropbara från automationer och från Siri Shortcuts via companion-appen)
SERVICE_START_CLIMATIZATION: Final = "start_climatization"
SERVICE_STOP_CLIMATIZATION: Final = "stop_climatization"
SERVICE_START_ENGINE: Final = "start_engine"
SERVICE_STOP_ENGINE: Final = "stop_engine"
ATTR_VIN: Final = "vin"
ATTR_MINUTES: Final = "minutes"

# Händelsen när en knapp i en notis trycks
EVENT_NOTIFICATION_ACTION: Final = "mobile_app_notification_action"
ACTION_PREFIX: Final = "SMGD_VOLVO_STOP"

# Dispatcher-signal: när en timer-switch ändrar tillstånd (så återstående-tid-sensorn kan uppdateras).
SIGNAL_TIMER_UPDATE: Final = f"{DOMAIN}_timer_update"


def timer_signal(vin: str, key: str) -> str:
    """Signalnamn för en bils timer-switch."""
    return f"{SIGNAL_TIMER_UPDATE}_{vin}_{key}".lower()


# Live Activity / notis
NOTIFY_SERVICE_DOMAIN: Final = "notify"
LIVE_TAG_PREFIX: Final = "smgd_volvo"
# Volvo kör förvärmning (climatization) en fast tid; vi speglar det med en lokal timer.
# Motorstart tar runtimeMinutes (max 15) som skickas till API:t OCH styr timern.
COLOR_RUNNING: Final = "#2A6FDB"  # blå medan förvärmningen går
COLOR_ENGINE: Final = "#FF9F0A"  # bärnsten medan motorn/motorvärmaren går
COLOR_DONE: Final = "#34C759"  # grön när den är klar
# Så länge ligger "klar" kvar på låsskärmen innan aktiviteten tas bort.
FINISHED_CLEAR_SECONDS: Final = 600
