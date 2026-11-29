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
    """Alternativ per bil: tider och notismål för Live Activities."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Visa/spara alternativen."""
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
            step_id="init", data_schema=vol.Schema(schema_dict)
        )
