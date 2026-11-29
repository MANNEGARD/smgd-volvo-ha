"""Konfigurationsflöde för SMGD Volvo.

DriveLog-mönstret: användaren matar in Client ID + Client Secret + API-nyckel själv (ingen
``application_credentials``). Rätt Volvo ID-server väljs utifrån Client ID (se ``auth.py``). Efter
inloggning (OAuth2/PKCE) väljs vilka bilar på kontot som ska läggas till – alla i samma post och med
delad token.
"""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any, override

from volvocarsapi.api import VolvoCarsApi
from volvocarsapi.auth import AccessTokenManager
from volvocarsapi.models import VolvoApiException, VolvoCarsVehicle
import voluptuous as vol

from homeassistant.config_entries import (
    SOURCE_REAUTH,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_ACCESS_TOKEN
from homeassistant.core import callback
from homeassistant.helpers import config_entry_oauth2_flow
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .auth import VolvoOAuth2Implementation
from .const import (
    CONF_API_KEY,
    CONF_CLIENT_ID,
    CONF_CLIENT_SECRET,
    CONF_TOKEN,
    CONF_VINS,
    CONF_WEBHOOK_ID,
    DEFAULT_CLIMATIZATION_MINUTES,
    DEFAULT_ENGINE_MINUTES,
    DOMAIN,
    MAX_CLIMATIZATION_MINUTES,
    MAX_ENGINE_MINUTES,
    MIN_CLIMATIZATION_MINUTES,
    MIN_ENGINE_MINUTES,
    NAME,
    OPT_CLIMATIZATION_MINUTES,
    OPT_ENGINE_MINUTES,
    OPT_LIVE_TARGETS,
    OPT_VEHICLES,
)
from .shortcut_actions import ACTIONS, LABELS, shortcut_url
from .shortcuts import async_base_url, new_webhook_id

_LOGGER = logging.getLogger(__name__)

STEP_USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_CLIENT_ID): TextSelector(
            TextSelectorConfig(type=TextSelectorType.TEXT)
        ),
        vol.Required(CONF_CLIENT_SECRET): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        ),
    }
)

STEP_API_KEY_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_API_KEY): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        ),
    }
)


class _StaticTokenManager(AccessTokenManager):
    """Token-hanterare som bara lämnar ut en redan hämtad access token (för config-flödet)."""

    def __init__(self, session: Any, access_token: str) -> None:
        super().__init__(session)
        self._access_token = access_token

    @override
    async def async_get_access_token(self) -> str:
        return self._access_token


class SmgdVolvoFlowHandler(
    config_entry_oauth2_flow.AbstractOAuth2FlowHandler, domain=DOMAIN
):
    """OAuth2-flöde med lokalt inmatade uppgifter."""

    DOMAIN = DOMAIN

    def __init__(self) -> None:
        """Initiera flödet."""
        super().__init__()
        self._config: dict[str, Any] = {}
        self._vehicles: list[VolvoCarsVehicle] = []

    @property
    @override
    def logger(self) -> logging.Logger:
        return _LOGGER

    @property
    @override
    def extra_authorize_data(self) -> dict[str, Any]:
        # Scope läggs till av implementationen (auth.py).
        return {}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: Any) -> OptionsFlow:
        """Hämta alternativflödet."""
        return SmgdVolvoOptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Steg 1: Client ID + Client Secret."""
        if user_input is not None:
            client_id = user_input[CONF_CLIENT_ID].strip()
            client_secret = user_input[CONF_CLIENT_SECRET].strip()
            self._config[CONF_CLIENT_ID] = client_id
            self._config[CONF_CLIENT_SECRET] = client_secret
            self._register_implementation(client_id, client_secret)
            return await self.async_step_auth()

        return self.async_show_form(step_id="user", data_schema=STEP_USER_SCHEMA)

    def _register_implementation(self, client_id: str, client_secret: str) -> None:
        implementation = VolvoOAuth2Implementation(self.hass, client_id, client_secret)
        config_entry_oauth2_flow.async_register_implementation(
            self.hass, DOMAIN, implementation
        )
        self.flow_impl = implementation

    @override
    async def async_oauth_create_entry(self, data: dict[str, Any]) -> ConfigFlowResult:
        """Efter lyckad inloggning: spara token och fortsätt."""
        self._config.update(data)

        if self.source == SOURCE_REAUTH:
            reauth_entry = self._get_reauth_entry()
            return self.async_update_reload_and_abort(
                reauth_entry,
                data={
                    **reauth_entry.data,
                    CONF_TOKEN: self._config[CONF_TOKEN],
                    "auth_implementation": self._config["auth_implementation"],
                },
            )

        return await self.async_step_api_key()

    async def async_step_api_key(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Steg 2: API-nyckel. Läser in bilarna för att validera nyckeln."""
        errors: dict[str, str] = {}

        if user_input is not None:
            api_key = user_input[CONF_API_KEY].strip()
            try:
                self._vehicles = await self._async_load_vehicles(api_key)
            except VolvoApiException:
                _LOGGER.exception("Kunde inte läsa in bilar")
                errors["base"] = "cannot_load_vehicles"
            else:
                self._config[CONF_API_KEY] = api_key
                return await self.async_step_vehicles()

        return self.async_show_form(
            step_id="api_key", data_schema=STEP_API_KEY_SCHEMA, errors=errors
        )

    async def async_step_vehicles(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Steg 3: välj vilka bilar som ska läggas till."""
        errors: dict[str, str] = {}

        if not self._vehicles:
            return self.async_abort(reason="no_vehicles")

        if user_input is not None:
            vins = user_input[CONF_VINS]
            if vins:
                self._config[CONF_VINS] = vins
                return await self._async_create()
            errors["base"] = "no_vehicles"

        options = [
            SelectOptionDict(
                value=v.vin, label=f"{v.description.model} ({v.vin})"
            )
            for v in self._vehicles
        ]
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_VINS, default=[v.vin for v in self._vehicles]
                ): SelectSelector(
                    SelectSelectorConfig(options=options, multiple=True)
                ),
            }
        )
        return self.async_show_form(
            step_id="vehicles", data_schema=schema, errors=errors
        )

    async def _async_create(self) -> ConfigFlowResult:
        await self.async_set_unique_id(self._config[CONF_CLIENT_ID])
        self._abort_if_unique_id_configured()
        count = len(self._config[CONF_VINS])
        return self.async_create_entry(
            title=f"{NAME} ({count} bilar)", data=self._config
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Starta ny inloggning."""
        self._config = dict(entry_data)
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Bekräfta ny inloggning."""
        if user_input is None:
            return self.async_show_form(
                step_id="reauth_confirm",
                description_placeholders={"name": self._get_reauth_entry().title},
            )
        self._register_implementation(
            self._config[CONF_CLIENT_ID], self._config[CONF_CLIENT_SECRET]
        )
        return await self.async_step_auth()

    async def _async_load_vehicles(self, api_key: str) -> list[VolvoCarsVehicle]:
        session = async_get_clientsession(self.hass)
        access_token = self._config[CONF_TOKEN][CONF_ACCESS_TOKEN]
        api = VolvoCarsApi(
            session, _StaticTokenManager(session, access_token), api_key
        )

        vehicles: list[VolvoCarsVehicle] = []
        for vin in await api.async_get_vehicles():
            vehicle = await api.async_get_vehicle_details(vin)
            if vehicle:
                vehicles.append(vehicle)
        return vehicles


class SmgdVolvoOptionsFlow(OptionsFlow):
    """Alternativ: tider och notismål per bil, och adresserna för genvägar (Apple Watch/Siri)."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Meny."""
        return self.async_show_menu(
            step_id="init", menu_options=["vehicle_settings", "shortcuts"]
        )

    async def async_step_shortcuts(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Visa genvägsadresserna; kan skapa en ny adress (den gamla slutar då fungera)."""
        entry = self.config_entry
        if user_input is not None:
            if user_input.get("regenerate"):
                old_id = entry.data.get(CONF_WEBHOOK_ID)
                if old_id and "cloud" in self.hass.config.components:
                    from homeassistant.components import cloud  # noqa: PLC0415

                    try:
                        await cloud.async_delete_cloudhook(self.hass, old_id)
                    except Exception:  # noqa: BLE001 - finns ingen molnadress är det inget att ta bort
                        _LOGGER.debug("Ingen molnadress att ta bort för den gamla genvägsadressen")
                # Ändrade data laddar om posten, så den nya adressen registreras direkt.
                self.hass.config_entries.async_update_entry(
                    entry, data={**entry.data, CONF_WEBHOOK_ID: new_webhook_id()}
                )
            return self.async_create_entry(data=dict(entry.options))

        return self.async_show_form(
            step_id="shortcuts",
            data_schema=vol.Schema({vol.Optional("regenerate", default=False): BooleanSelector()}),
            description_placeholders={"urls": await self._async_shortcut_urls()},
        )

    async def _async_shortcut_urls(self) -> str:
        entry = self.config_entry
        webhook_id = entry.data.get(CONF_WEBHOOK_ID)
        if not webhook_id:
            return "Adressen skapas när integrationen har laddats. Öppna det här steget igen."
        base = await async_base_url(self.hass, webhook_id)
        if base is None:
            return (
                "Home Assistant har ingen extern adress. Ange en under Inställningar → System → "
                f"Nätverk (eller använd Nabu Casa). Sökväg: /api/webhook/{webhook_id}"
            )
        runtime_data = getattr(entry, "runtime_data", None)
        vehicles = runtime_data.vehicles if runtime_data else {}
        several = len(vehicles) > 1
        names = {"climatization": "Förvärmning", "engine": "Motorvärmare"}
        lines: list[str] = []
        for vin, runtime in vehicles.items():
            if several:
                lines.append(f"**{runtime.context.vehicle.description.model} ({vin})**")
            for key, name in names.items():
                if key not in runtime.switches:
                    continue
                for action, (switch_key, op) in ACTIONS.items():
                    if switch_key == key:
                        url = shortcut_url(base, action, vin if several else None)
                        lines.append(f"- {name} – {LABELS[op]}: `{url}`")
        return "\n".join(lines) if lines else "Inga bilar med förvärmning eller motorstart."

    async def async_step_vehicle_settings(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Tider och notismål per bil."""
        entry = self.config_entry
        vins: list[str] = list(entry.data[CONF_VINS])

        if user_input is not None:
            vehicles_opts: dict[str, dict[str, Any]] = {}
            for vin in vins:
                vehicles_opts[vin] = {
                    OPT_CLIMATIZATION_MINUTES: int(
                        user_input[f"{vin}_{OPT_CLIMATIZATION_MINUTES}"]
                    ),
                    OPT_ENGINE_MINUTES: int(
                        user_input[f"{vin}_{OPT_ENGINE_MINUTES}"]
                    ),
                    OPT_LIVE_TARGETS: user_input.get(f"{vin}_{OPT_LIVE_TARGETS}", []),
                }
            return self.async_create_entry(data={OPT_VEHICLES: vehicles_opts})

        current = entry.options.get(OPT_VEHICLES, {})
        notify_targets = sorted(
            service
            for service in self.hass.services.async_services().get("notify", {})
            if service.startswith("mobile_app")
        )
        target_options = [
            SelectOptionDict(value=t, label=t) for t in notify_targets
        ]

        schema_dict: dict[Any, Any] = {}
        for vin in vins:
            cur = current.get(vin, {})
            schema_dict[
                vol.Required(
                    f"{vin}_{OPT_CLIMATIZATION_MINUTES}",
                    default=cur.get(
                        OPT_CLIMATIZATION_MINUTES, DEFAULT_CLIMATIZATION_MINUTES
                    ),
                )
            ] = NumberSelector(
                NumberSelectorConfig(
                    min=MIN_CLIMATIZATION_MINUTES,
                    max=MAX_CLIMATIZATION_MINUTES,
                    step=5,
                    mode=NumberSelectorMode.BOX,
                )
            )
            schema_dict[
                vol.Required(
                    f"{vin}_{OPT_ENGINE_MINUTES}",
                    default=cur.get(OPT_ENGINE_MINUTES, DEFAULT_ENGINE_MINUTES),
                )
            ] = NumberSelector(
                NumberSelectorConfig(
                    min=MIN_ENGINE_MINUTES,
                    max=MAX_ENGINE_MINUTES,
                    step=1,
                    mode=NumberSelectorMode.BOX,
                )
            )
            schema_dict[
                vol.Optional(
                    f"{vin}_{OPT_LIVE_TARGETS}",
                    default=cur.get(OPT_LIVE_TARGETS, []),
                )
            ] = SelectSelector(
                SelectSelectorConfig(
                    options=target_options, multiple=True, custom_value=True
                )
            )

        return self.async_show_form(
            step_id="vehicle_settings", data_schema=vol.Schema(schema_dict)
        )
