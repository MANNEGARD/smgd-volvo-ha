"""Volvo-switchar: förvärmning och motorstart som toggle i stället för knappar.

Volvos officiella API kan inte bekräfta om förvärmningen faktiskt går just nu. Switchen är därför
*optimistisk*: den slås PÅ när kommandot lyckas, står kvar den inställda tiden och slås AV automatiskt
när tiden gått ut. Misslyckas starten ligger reglaget kvar som AV (ingen felaktig nedräkning).
Osäkerheten visas som attribut. En Live Activity med nedräkning startas samtidigt (se
``notifications.py``), och en "återstående tid"-sensor exponeras (se ``sensor.py``).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
import logging
from typing import Any, override

from volvocarsapi.models import VolvoApiException

from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_call_later, async_track_time_interval
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.util import dt as dt_util

from .const import (
    COLOR_DONE,
    COLOR_ENGINE,
    COLOR_RUNNING,
    COMMAND_OK_STATUSES,
    DEFAULT_CLIMATIZATION_MINUTES,
    DEFAULT_ENGINE_MINUTES,
    DOMAIN,
    EVENT_NOTIFICATION_ACTION,
    FINISHED_CLEAR_SECONDS,
    MANUFACTURER,
    MAX_CLIMATIZATION_MINUTES,
    MAX_ENGINE_MINUTES,
    MIN_CLIMATIZATION_MINUTES,
    MIN_ENGINE_MINUTES,
    OPT_CLIMATIZATION_MINUTES,
    OPT_ENGINE_MINUTES,
    OPT_LIVE_TARGETS,
    OPT_VEHICLES,
    timer_signal,
)
from .coordinator import VehicleRuntime, VolvoConfigEntry
from .entity import VolvoBaseEntity, VolvoEntityDescription
from .notifications import (
    async_clear_live_activity,
    async_finish_live_activity,
    async_push_live_activity,
    live_tag,
    stop_action,
)

PARALLEL_UPDATES = 0
_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True, kw_only=True)
class VolvoSwitchDescription(VolvoEntityDescription, SwitchEntityDescription):
    """Beskriver en Volvo timer-switch."""

    start_command: str
    stop_command: str
    required_start_key: str
    required_stop_key: str
    minutes_option: str
    default_minutes: int
    min_minutes: int
    max_minutes: int
    feature_name: str
    accent: str = COLOR_RUNNING
    send_runtime_minutes: bool = False


_DESCRIPTIONS: tuple[VolvoSwitchDescription, ...] = (
    VolvoSwitchDescription(
        key="climatization",
        translation_key="climatization",
        icon="mdi:air-conditioner",
        start_command="climatization-start",
        stop_command="climatization-stop",
        required_start_key="CLIMATIZATION_START",
        required_stop_key="CLIMATIZATION_STOP",
        minutes_option=OPT_CLIMATIZATION_MINUTES,
        default_minutes=DEFAULT_CLIMATIZATION_MINUTES,
        min_minutes=MIN_CLIMATIZATION_MINUTES,
        max_minutes=MAX_CLIMATIZATION_MINUTES,
        feature_name="Förvärmning",
    ),
    VolvoSwitchDescription(
        key="engine",
        translation_key="engine",
        icon="mdi:engine",
        start_command="engine-start",
        stop_command="engine-stop",
        required_start_key="ENGINE_START",
        required_stop_key="ENGINE_STOP",
        minutes_option=OPT_ENGINE_MINUTES,
        default_minutes=DEFAULT_ENGINE_MINUTES,
        min_minutes=MIN_ENGINE_MINUTES,
        max_minutes=MAX_ENGINE_MINUTES,
        feature_name="Motorvärmare",
        accent=COLOR_ENGINE,
        send_runtime_minutes=True,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: VolvoConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Sätt upp switcharna för varje bil som stödjer kommandot."""
    entities: list[TimedCommandSwitch] = []
    for runtime in entry.runtime_data.vehicles.values():
        for description in _DESCRIPTIONS:
            if description.required_start_key in runtime.context.supported_commands:
                switch = TimedCommandSwitch(runtime, description, entry)
                runtime.switches[description.key] = switch
                entities.append(switch)
    async_add_entities(entities)


class TimedCommandSwitch(VolvoBaseEntity, SwitchEntity, RestoreEntity):
    """Optimistisk toggle med timer, Live Activity-nedräkning och Stoppa-knapp."""

    entity_description: VolvoSwitchDescription

    def __init__(
        self,
        runtime: VehicleRuntime,
        description: VolvoSwitchDescription,
        entry: VolvoConfigEntry,
    ) -> None:
        """Initiera switchen."""
        super().__init__(runtime, description)
        self._entry = entry
        self._attr_is_on = False
        self._end_time: datetime | None = None
        self._total_seconds: int = 0
        self._timer_unsub: Callable[[], None] | None = None
        self._update_unsub: Callable[[], None] | None = None
        self._action_unsub: Callable[[], None] | None = None
        self._clear_unsub: Callable[[], None] | None = None

    # --- alternativ (per bil) --------------------------------------------------------------

    def _vehicle_options(self) -> dict[str, Any]:
        return self._entry.options.get(OPT_VEHICLES, {}).get(self.vin, {})

    def _minutes(self) -> int:
        desc = self.entity_description
        value = self._vehicle_options().get(desc.minutes_option, desc.default_minutes)
        try:
            minutes = int(value)
        except (TypeError, ValueError):
            minutes = desc.default_minutes
        return max(desc.min_minutes, min(desc.max_minutes, minutes))

    def _live_targets(self) -> list[str]:
        targets = self._vehicle_options().get(OPT_LIVE_TARGETS, [])
        return [str(t) for t in targets] if isinstance(targets, list) else []

    # --- tillstånd -------------------------------------------------------------------------

    @property
    def end_time(self) -> datetime | None:
        """När nedräkningen slutar (UTC), eller None."""
        return self._end_time

    @property
    @override
    def is_on(self) -> bool:
        return self._attr_is_on

    @property
    @override
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "status_source": "optimistiskt – Volvos API bekräftar inte om funktionen går",
            "end_time": self._end_time.isoformat() if self._end_time else None,
            "total_seconds": self._total_seconds if self._attr_is_on else None,
            "minutes": self._minutes(),
        }

    # --- livscykel -------------------------------------------------------------------------

    @override
    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()

        # Återställ pågående nedräkning efter omstart.
        if (last := await self.async_get_last_state()) is not None and last.state == "on":
            raw_end = last.attributes.get("end_time")
            end_dt = dt_util.parse_datetime(raw_end) if raw_end else None
            if end_dt and end_dt > dt_util.utcnow():
                self._attr_is_on = True
                self._end_time = end_dt
                # Den tid nedräkningen startades med (kan skilja från inställningen när den
                # startades från en tjänst/Siri med egna minuter). Äldre tillstånd saknar värdet.
                try:
                    stored_total = int(last.attributes.get("total_seconds") or 0)
                except (TypeError, ValueError):
                    stored_total = 0
                remaining = int((end_dt - dt_util.utcnow()).total_seconds())
                self._total_seconds = max(stored_total or self._minutes() * 60, remaining)
                self._schedule_expiry()
                self._schedule_updates()

        self._action_unsub = self.hass.bus.async_listen(
            EVENT_NOTIFICATION_ACTION, self._handle_notification_action
        )

    @override
    async def async_will_remove_from_hass(self) -> None:
        self._cancel_timer()
        self._cancel_updates()
        self._cancel_clear()
        if self._action_unsub:
            self._action_unsub()
            self._action_unsub = None

    @callback
    def _handle_notification_action(self, event: Event) -> None:
        if event.data.get("action") == stop_action(self.vin, self.entity_description.key):
            self.hass.async_create_task(self._async_stop_from_notification())

    async def _async_stop_from_notification(self) -> None:
        """Stoppa-knappen i notisen: ett stopp som bilen inte tog emot loggas som varning."""
        try:
            await self.async_turn_off()
        except HomeAssistantError as err:
            _LOGGER.warning(
                "%s: stoppet från notisen togs inte emot av bilen: %s",
                self.entity_description.feature_name,
                err,
            )

    # --- kommandon -------------------------------------------------------------------------

    @override
    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.async_start()

    async def async_start(self, minutes: int | None = None) -> None:
        """Starta med valfri varaktighet (används av switchen och tjänsterna/Siri)."""
        desc = self.entity_description
        if minutes is None:
            minutes = self._minutes()
        else:
            minutes = max(desc.min_minutes, min(desc.max_minutes, int(minutes)))
        body = {"runtimeMinutes": minutes} if desc.send_runtime_minutes else None

        try:
            result = await self.runtime.context.api.async_execute_command(
                desc.start_command, body
            )
        except VolvoApiException as ex:
            raise self._command_error(desc.start_command, message=ex.message) from ex

        status = result.invoke_status if result else ""
        if status not in COMMAND_OK_STATUSES:
            raise self._command_error(
                desc.start_command,
                status=status,
                message=result.message if result else "",
            )

        self._cancel_clear()
        self._attr_is_on = True
        self._total_seconds = minutes * 60
        self._end_time = dt_util.utcnow() + timedelta(minutes=minutes)
        self._schedule_expiry()
        self._schedule_updates()
        self.async_write_ha_state()
        self._dispatch()
        await self._start_notification()

    @override
    async def async_turn_off(self, **kwargs: Any) -> None:
        desc = self.entity_description
        # Reglaget och nedräkningen slås alltid av lokalt: Volvos API kan inte bekräfta läget, och en
        # nedräkning som ligger kvar efter ett stopp vore fel. Men ett stopp som bilen inte tog emot
        # räknas inte som lyckat – felet visas efteråt i stället för att bara loggas.
        error: HomeAssistantError | None = None
        if desc.required_stop_key in self.runtime.context.supported_commands:
            try:
                result = await self.runtime.context.api.async_execute_command(
                    desc.stop_command
                )
            except VolvoApiException as ex:
                error = self._command_error(desc.stop_command, message=ex.message)
            else:
                status = result.invoke_status if result else ""
                if status not in COMMAND_OK_STATUSES:
                    error = self._command_error(
                        desc.stop_command,
                        status=status,
                        message=result.message if result else "",
                    )

        self._cancel_timer()
        self._cancel_updates()
        self._cancel_clear()
        self._attr_is_on = False
        self._end_time = None
        self.async_write_ha_state()
        self._dispatch()
        await self._clear_notification()
        if error is not None:
            raise error

    # --- timer -----------------------------------------------------------------------------

    @callback
    def _schedule_expiry(self) -> None:
        self._cancel_timer()
        if not self._end_time:
            return
        delay = (self._end_time - dt_util.utcnow()).total_seconds()
        self._timer_unsub = async_call_later(self.hass, max(0.0, delay), self._expire)

    @callback
    def _cancel_timer(self) -> None:
        if self._timer_unsub:
            self._timer_unsub()
            self._timer_unsub = None

    @callback
    def _schedule_updates(self) -> None:
        """Pusha glesa uppdateringar så progressbaren dräneras (chronometern tickar själv)."""
        self._cancel_updates()
        interval = max(60, self._total_seconds // 15)
        self._update_unsub = async_track_time_interval(
            self.hass, self._async_push_update, timedelta(seconds=interval)
        )

    @callback
    def _cancel_updates(self) -> None:
        if self._update_unsub:
            self._update_unsub()
            self._update_unsub = None

    @callback
    def _cancel_clear(self) -> None:
        if self._clear_unsub:
            self._clear_unsub()
            self._clear_unsub = None

    async def _async_push_update(self, _now: datetime) -> None:
        targets = self._live_targets()
        if not targets or not self._attr_is_on or not self._end_time:
            return
        remaining = int((self._end_time - dt_util.utcnow()).total_seconds())
        if remaining <= 0:
            return
        await async_push_live_activity(
            self.hass,
            targets,
            tag=live_tag(self.vin, self.entity_description.key),
            action_id=stop_action(self.vin, self.entity_description.key),
            title=self._notif_title(),
            message=self._running_message(),
            accent=self.entity_description.accent,
            icon=self.entity_description.icon or "mdi:car",
            end_timestamp=int(self._end_time.timestamp()),
            remaining_seconds=remaining,
            total_seconds=self._total_seconds or remaining,
            update=True,
        )

    @callback
    def _expire(self, _now: datetime) -> None:
        self._timer_unsub = None
        self._cancel_updates()
        self._attr_is_on = False
        self._end_time = None
        self.async_write_ha_state()
        self._dispatch()
        self.hass.async_create_task(self._finish_notification())

    @callback
    def _dispatch(self) -> None:
        async_dispatcher_send(
            self.hass, timer_signal(self.vin, self.entity_description.key)
        )

    # --- notiser ---------------------------------------------------------------------------

    def _notif_title(self) -> str:
        # Funktionen står i rubriken: på låsskärmen ersätter nedräkningen meddelanderaden, så
        # rubriken är det enda som hela tiden säger vad det är som räknar ned.
        model = self.runtime.context.vehicle.description.model
        return f"{self.entity_description.feature_name} · {MANUFACTURER} {model}"

    def _end_clock(self) -> str:
        """Sluttiden som klockslag (lokal tid)."""
        return (
            dt_util.as_local(self._end_time).strftime("%H:%M") if self._end_time else ""
        )

    def _running_message(self) -> str:
        # Visas där nedräkningen inte tar meddelanderadens plats (vanlig notis, Android).
        return f"Klar {self._end_clock()}"

    async def _start_notification(self) -> None:
        targets = self._live_targets()
        if not targets or not self._end_time:
            return
        await async_push_live_activity(
            self.hass,
            targets,
            tag=live_tag(self.vin, self.entity_description.key),
            action_id=stop_action(self.vin, self.entity_description.key),
            title=self._notif_title(),
            message=self._running_message(),
            accent=self.entity_description.accent,
            icon=self.entity_description.icon or "mdi:car",
            end_timestamp=int(self._end_time.timestamp()),
            remaining_seconds=self._total_seconds,
            total_seconds=self._total_seconds,
        )

    async def _finish_notification(self) -> None:
        targets = self._live_targets()
        if not targets:
            return
        await async_finish_live_activity(
            self.hass,
            targets,
            tag=live_tag(self.vin, self.entity_description.key),
            title=self._notif_title(),
            message="Klar",
            accent=COLOR_DONE,
            icon=self.entity_description.icon or "mdi:car",
            short_text="Klar",
        )
        # Låt "klar" stå kvar en stund och städa sedan låsskärmen. Utan detta ligger aktiviteten
        # kvar tills iOS själv tar bort den (upp till åtta timmar).
        self._cancel_clear()
        self._clear_unsub = async_call_later(
            self.hass, FINISHED_CLEAR_SECONDS, self._async_clear_finished
        )

    async def _async_clear_finished(self, _now: datetime) -> None:
        self._clear_unsub = None
        if not self._attr_is_on:
            await self._clear_notification()

    async def _clear_notification(self) -> None:
        targets = self._live_targets()
        if not targets:
            return
        await async_clear_live_activity(
            self.hass, targets, live_tag(self.vin, self.entity_description.key)
        )

    # --- fel -------------------------------------------------------------------------------

    def _command_error(
        self, command: str, *, status: str = "", message: str = ""
    ) -> HomeAssistantError:
        return HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="command_failure",
            translation_placeholders={
                "command": command,
                "status": status,
                "message": message,
            },
        )
