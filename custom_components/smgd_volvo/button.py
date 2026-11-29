"""Volvo buttons."""

from dataclasses import dataclass
import logging
from typing import override

from volvocarsapi.models import VolvoApiException

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN
from .coordinator import VolvoConfigEntry
from .entity import VolvoBaseEntity, VolvoEntityDescription

PARALLEL_UPDATES = 0
_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True, kw_only=True)
class VolvoButtonDescription(VolvoEntityDescription, ButtonEntityDescription):
    """Describes a Volvo button entity."""

    api_command: str
    required_command_key: str
    data: dict[str, int] | None = None


# OBS: climatization och engine är switchar (se switch.py), inte knappar.
_DESCRIPTIONS: tuple[VolvoButtonDescription, ...] = (
    VolvoButtonDescription(
        key="flash",
        api_command="flash",
        required_command_key="FLASH",
    ),
    VolvoButtonDescription(
        key="honk",
        api_command="honk",
        required_command_key="HONK",
    ),
    VolvoButtonDescription(
        key="honk_flash",
        api_command="honk-flash",
        required_command_key="HONK_AND_FLASH",
    ),
    VolvoButtonDescription(
        key="lock_reduced_guard",
        api_command="lock-reduced-guard",
        required_command_key="LOCK_REDUCED_GUARD",
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: VolvoConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up buttons."""
    entities: list[VolvoButton] = []
    for runtime in entry.runtime_data.vehicles.values():
        for description in _DESCRIPTIONS:
            if description.required_command_key in runtime.context.supported_commands:
                entities.append(VolvoButton(runtime, description))
    async_add_entities(entities)


class VolvoButton(VolvoBaseEntity, ButtonEntity):
    """Volvo button."""

    entity_description: VolvoButtonDescription

    @override
    async def async_press(self) -> None:
        """Handle the button press."""

        command = self.entity_description.api_command
        _LOGGER.debug("Command %s executing", command)

        try:
            result = await self.runtime.context.api.async_execute_command(
                self.entity_description.api_command, self.entity_description.data
            )
        except VolvoApiException as ex:
            _LOGGER.debug("Command '%s' error", command)
            self._raise(command, message=ex.message, exception=ex)

        status = result.invoke_status if result else ""

        if status != "COMPLETED":
            self._raise(
                command, status=status, message=result.message if result else ""
            )

    def _raise(
        self,
        command: str,
        *,
        status: str = "",
        message: str = "",
        exception: Exception | None = None,
    ) -> None:
        error = HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="command_failure",
            translation_placeholders={
                "command": command,
                "status": status,
                "message": message,
            },
        )

        if exception:
            raise error from exception

        raise error
