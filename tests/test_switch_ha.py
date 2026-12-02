"""Reglagen i en riktig Home Assistant-instans med en låtsasbil (kräver pytest-homeassistant-custom-component).

Körs lokalt:  pip install pytest-homeassistant-custom-component volvocarsapi && pytest
Utan det paketet hoppas filen över; de fristående testerna körs alltid.
"""

from datetime import timedelta
from types import SimpleNamespace

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import State  # noqa: E402
from homeassistant.exceptions import HomeAssistantError  # noqa: E402
from homeassistant.util import dt as dt_util  # noqa: E402
from pytest_homeassistant_custom_component.common import (  # noqa: E402
    MockConfigEntry,
    MockEntityPlatform,
    async_fire_time_changed,
    async_mock_service,
    mock_restore_cache,
)
from volvocarsapi.models import VolvoApiException  # noqa: E402

from custom_components.smgd_volvo.const import (  # noqa: E402
    COLOR_DONE,
    COLOR_ENGINE,
    COLOR_RUNNING,
    DOMAIN,
    EVENT_NOTIFICATION_ACTION,
    FINISHED_CLEAR_SECONDS,
)
from custom_components.smgd_volvo.switch import _DESCRIPTIONS, TimedCommandSwitch  # noqa: E402

VIN = "YV1XZK5V6R1234567"
TARGET = "mobile_app_test"
# Utan enhetsregister och översättningar får entiteten det här id:t i testet.
ENTITY_ID = f"switch.smgd_volvo_{VIN.lower()}_climatization"
CLIMATE, ENGINE = _DESCRIPTIONS


class FakeApi:
    """Bilen: svarar med en status per kommando, eller kastar ett API-fel."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict | None]] = []
        self.status: dict[str, str] = {}
        self.raises: set[str] = set()

    async def async_execute_command(self, command: str, body: dict | None = None):
        self.calls.append((command, body))
        if command in self.raises:
            raise VolvoApiException("bilen svarar inte")
        return SimpleNamespace(invoke_status=self.status.get(command, "COMPLETED"), message="")


async def make_switch(hass, description=CLIMATE, *, minutes=30, targets=(TARGET,), commands=None):
    api = FakeApi()
    vehicle = SimpleNamespace(vin=VIN, description=SimpleNamespace(model="XC60"), model_year=2024, fuel_type="PETROL")
    supported = commands if commands is not None else ["CLIMATIZATION_START", "CLIMATIZATION_STOP", "ENGINE_START", "ENGINE_STOP"]
    runtime = SimpleNamespace(context=SimpleNamespace(api=api, vehicle=vehicle, supported_commands=supported), switches={})
    entry = MockConfigEntry(domain=DOMAIN, options={"vehicles": {VIN: {
        "live_targets": list(targets), "climatization_minutes": minutes, "engine_minutes": 10}}})
    entry.add_to_hass(hass)
    switch = TimedCommandSwitch(runtime, description, entry)
    await MockEntityPlatform(hass, domain="switch", platform_name=DOMAIN).async_add_entities([switch])
    return switch, api


@pytest.fixture
def notify(hass):
    return async_mock_service(hass, "notify", TARGET)


def state(hass, switch):
    return hass.states.get(switch.entity_id)


async def test_start_turns_on_and_starts_the_live_activity(hass, notify):
    switch, api = await make_switch(hass)
    before = dt_util.utcnow()
    await switch.async_turn_on()
    await hass.async_block_till_done()

    assert api.calls == [("climatization-start", None)]
    s = state(hass, switch)
    assert s.state == "on" and s.attributes["total_seconds"] == 1800
    end = dt_util.parse_datetime(s.attributes["end_time"])
    assert timedelta(minutes=29, seconds=58) <= end - before <= timedelta(minutes=30, seconds=2)

    assert len(notify) == 1
    data = notify[0].data
    assert data["title"] == "Förvärmning"  # en bil: kort rubrik för klockan
    assert data["message"] == "Volvo XC60"
    d = data["data"]
    assert d["live_update"] is True and d["tag"] == f"smgd_volvo_{VIN.lower()}_climatization"
    assert d["chronometer"] is True and d["when"] == int(end.timestamp()) and "when_relative" not in d
    # Ingen progress: då visar Apple Watch nedräkningen, och dess stapel töms av sig själv.
    assert "progress" not in d and "progress_max" not in d
    assert d["critical_text"] == dt_util.as_local(end).strftime("%H:%M")
    assert d["color"] == COLOR_RUNNING and "silent" not in d
    assert d["actions"][0]["action"] == f"SMGD_VOLVO_STOP_{VIN}_CLIMATIZATION"


async def test_engine_sends_runtime_and_uses_its_own_colour(hass, notify):
    switch, api = await make_switch(hass, ENGINE)
    await switch.async_start(99)  # över Volvos gräns: kapas till 15
    await hass.async_block_till_done()
    assert api.calls == [("engine-start", {"runtimeMinutes": 15})]
    assert state(hass, switch).attributes["total_seconds"] == 900
    assert notify[0].data["data"]["color"] == COLOR_ENGINE
    assert notify[0].data["title"] == "Motorvärmare"
    assert notify[0].data["message"] == "Volvo XC60"


@pytest.mark.parametrize("failure", ["status", "exception"])
async def test_failed_start_leaves_the_switch_off_and_sends_nothing(hass, notify, failure):
    switch, api = await make_switch(hass)
    if failure == "status":
        api.status["climatization-start"] = "REJECTED"
    else:
        api.raises.add("climatization-start")
    with pytest.raises(HomeAssistantError):
        await switch.async_turn_on()
    await hass.async_block_till_done()
    s = state(hass, switch)
    assert s.state == "off" and s.attributes["end_time"] is None
    assert notify == []


async def test_no_pushes_while_the_countdown_runs(hass, notify):
    """Nedräkningen och stapeln går på enheten – inga uppdateringar som iOS kan strypa."""
    switch, _api = await make_switch(hass)
    await switch.async_turn_on()
    await hass.async_block_till_done()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=29))
    await hass.async_block_till_done()
    assert len(notify) == 1 and state(hass, switch).state == "on"


async def test_title_names_the_car_when_the_account_has_several(hass, notify):
    switch, _api = await make_switch(hass)
    switch._entry.runtime_data = SimpleNamespace(vehicles={VIN: object(), "YV1OTHER000000000": object()})
    await switch.async_turn_on()
    await hass.async_block_till_done()
    assert notify[0].data["title"] == "Förvärmning · XC60"


async def test_turn_off_stops_the_car_and_clears_the_activity(hass, notify):
    switch, api = await make_switch(hass)
    await switch.async_turn_on()
    await switch.async_turn_off()
    await hass.async_block_till_done()
    assert [c[0] for c in api.calls] == ["climatization-start", "climatization-stop"]
    assert state(hass, switch).state == "off"
    assert notify[-1].data == {"message": "clear_notification", "data": {"tag": f"smgd_volvo_{VIN.lower()}_climatization"}}
    # Inga fler uppdateringar efter stoppet.
    antal = len(notify)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=10))
    await hass.async_block_till_done()
    assert len(notify) == antal


@pytest.mark.parametrize("failure", ["status", "exception"])
async def test_failed_stop_turns_off_locally_but_reports_the_error(hass, notify, failure):
    """Nedräkningen får inte ligga kvar, men ett stopp som bilen inte tog emot är inte lyckat."""
    switch, api = await make_switch(hass)
    await switch.async_turn_on()
    if failure == "status":
        api.status["climatization-stop"] = "TIMEOUT"
    else:
        api.raises.add("climatization-stop")
    with pytest.raises(HomeAssistantError):
        await switch.async_turn_off()
    await hass.async_block_till_done()
    assert state(hass, switch).state == "off"
    assert notify[-1].data["message"] == "clear_notification"


async def test_stop_button_in_the_notification(hass, notify):
    switch, api = await make_switch(hass)
    await switch.async_turn_on()
    hass.bus.async_fire(EVENT_NOTIFICATION_ACTION, {"action": f"SMGD_VOLVO_STOP_{VIN}_ENGINE"})
    await hass.async_block_till_done()
    assert state(hass, switch).state == "on"  # en annan funktions knapp rör inte den här
    hass.bus.async_fire(EVENT_NOTIFICATION_ACTION, {"action": f"SMGD_VOLVO_STOP_{VIN}_CLIMATIZATION"})
    await hass.async_block_till_done()
    assert state(hass, switch).state == "off" and api.calls[-1][0] == "climatization-stop"


async def test_stop_button_when_the_car_refuses_does_not_crash(hass, notify, caplog):
    switch, api = await make_switch(hass)
    await switch.async_turn_on()
    api.raises.add("climatization-stop")
    hass.bus.async_fire(EVENT_NOTIFICATION_ACTION, {"action": f"SMGD_VOLVO_STOP_{VIN}_CLIMATIZATION"})
    await hass.async_block_till_done()
    assert state(hass, switch).state == "off"
    assert "togs inte emot av bilen" in caplog.text


async def test_expiry_shows_done_and_then_tidies_the_lock_screen(hass, notify):
    switch, api = await make_switch(hass, minutes=5)
    await switch.async_turn_on()
    await hass.async_block_till_done()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=5, seconds=1))
    await hass.async_block_till_done()

    assert state(hass, switch).state == "off"
    assert [c[0] for c in api.calls] == ["climatization-start"]  # bilen stannar själv: inget stoppkommando
    klar = notify[-1].data
    assert klar["title"] == "Förvärmning" and klar["message"] == "Volvo XC60"
    assert klar["data"]["critical_text"] == "Klar" and klar["data"]["color"] == COLOR_DONE
    assert "chronometer" not in klar["data"] and "silent" not in klar["data"]

    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=5, seconds=FINISHED_CLEAR_SECONDS + 5))
    await hass.async_block_till_done()
    assert notify[-1].data["message"] == "clear_notification"


async def test_a_new_start_cancels_the_pending_tidy_up(hass, notify):
    switch, _api = await make_switch(hass, minutes=5)
    await switch.async_turn_on()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=5, seconds=1))
    await hass.async_block_till_done()
    await switch.async_start(60)  # startas igen medan "klar" visas, nu i en timme
    await hass.async_block_till_done()
    antal = len(notify)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=FINISHED_CLEAR_SECONDS + 5))
    await hass.async_block_till_done()
    assert state(hass, switch).state == "on"
    assert all(c.data["message"] != "clear_notification" for c in notify[antal:])


async def test_no_targets_means_no_notifications(hass, notify):
    switch, _api = await make_switch(hass, targets=())
    await switch.async_turn_on()
    await switch.async_turn_off()
    await hass.async_block_till_done()
    assert notify == []


async def test_without_a_stop_command_the_switch_still_turns_off(hass, notify):
    switch, api = await make_switch(hass, commands=["CLIMATIZATION_START"])
    await switch.async_turn_on()
    await switch.async_turn_off()
    assert [c[0] for c in api.calls] == ["climatization-start"]
    assert state(hass, switch).state == "off"


async def test_countdown_survives_a_restart_with_the_time_it_was_started_with(hass, notify):
    end = dt_util.utcnow() + timedelta(minutes=7)
    mock_restore_cache(hass, [State(ENTITY_ID, "on",
                                    {"end_time": end.isoformat(), "total_seconds": 600})])
    switch, _api = await make_switch(hass)  # inställningen säger 30 min, men den startades med 10
    assert switch.entity_id == ENTITY_ID
    assert switch.is_on and switch.end_time == end and switch._total_seconds == 600
    async_fire_time_changed(hass, end + timedelta(seconds=1))
    await hass.async_block_till_done()
    assert state(hass, switch).state == "off" and notify[-1].data["data"]["critical_text"] == "Klar"


async def test_an_expired_countdown_is_not_restored(hass, notify):
    mock_restore_cache(hass, [State(ENTITY_ID, "on",
                                    {"end_time": (dt_util.utcnow() - timedelta(minutes=1)).isoformat()})])
    switch, _api = await make_switch(hass)
    assert not switch.is_on and notify == []


class FakeCoordinator:
    """Den medelsnabba koordinatorn: bara motorstatusen och lyssnarna."""

    def __init__(self) -> None:
        self.data = {}
        self._listeners = []

    def get_api_field(self, name):
        return self.data.get(name)

    def async_add_listener(self, cb, context=None):
        self._listeners.append(cb)
        return lambda: self._listeners.remove(cb)

    def push(self, value, reported_at=None):
        self.data["engineStatus"] = SimpleNamespace(value=value, timestamp=reported_at)
        for cb in list(self._listeners):
            cb()


async def make_switch_with_engine(hass, description=CLIMATE):
    coordinator = FakeCoordinator()
    coordinator.push("STOPPED")
    api = FakeApi()
    vehicle = SimpleNamespace(vin=VIN, description=SimpleNamespace(model="XC60"), model_year=2024, fuel_type="PETROL")
    supported = ["CLIMATIZATION_START", "CLIMATIZATION_STOP", "ENGINE_START", "ENGINE_STOP"]
    runtime = SimpleNamespace(context=SimpleNamespace(api=api, vehicle=vehicle, supported_commands=supported),
                              switches={}, medium_coordinator=coordinator)
    entry = MockConfigEntry(domain=DOMAIN, options={"vehicles": {VIN: {"live_targets": [TARGET]}}})
    entry.add_to_hass(hass)
    switch = TimedCommandSwitch(runtime, description, entry)
    await MockEntityPlatform(hass, domain="switch", platform_name=DOMAIN).async_add_entities([switch])
    return switch, api, coordinator


async def test_engine_start_cancels_the_activity_then_clears(hass, notify):
    switch, api, coordinator = await make_switch_with_engine(hass)
    await switch.async_turn_on()
    await hass.async_block_till_done()
    antal = len(notify)
    coordinator.push("RUNNING", dt_util.utcnow() + timedelta(seconds=5))
    await hass.async_block_till_done()
    assert state(hass, switch).state == "off"
    assert [c[0] for c in api.calls] == ["climatization-start"]  # inget stoppkommando
    # Först en avslutande uppdatering ("Avbruten", stoppad nedräkning) – den går fram i bakgrunden,
    # till skillnad från borttagningen – och därefter försök till borttagning.
    avbruten = notify[antal].data
    assert avbruten["data"]["critical_text"] == "Avbruten"
    assert "chronometer" not in avbruten["data"] and avbruten["data"]["color"] == COLOR_DONE
    assert notify[-1].data["message"] == "clear_notification"


async def test_engine_start_clears_even_if_the_cancel_update_fails(hass, notify, monkeypatch, caplog):
    """Misslyckas avbryt-uppdateringen ska notisen ändå tas bort (ingen regression)."""
    switch, _api, coordinator = await make_switch_with_engine(hass)
    await switch.async_turn_on()
    await hass.async_block_till_done()

    async def boom(*args, **kwargs):
        raise RuntimeError("notistjänsten strular")

    monkeypatch.setattr("custom_components.smgd_volvo.switch.async_finish_live_activity", boom)
    coordinator.push("RUNNING", dt_util.utcnow() + timedelta(seconds=5))
    await hass.async_block_till_done()

    assert state(hass, switch).state == "off"
    assert notify[-1].data["message"] == "clear_notification"
    assert "avbryt-uppdateringen misslyckades" in caplog.text


async def test_an_engine_already_running_or_an_old_report_does_not_stop_it(hass, notify):
    switch, _api, coordinator = await make_switch_with_engine(hass)
    await switch.async_turn_on()
    coordinator.push("RUNNING", dt_util.utcnow() - timedelta(minutes=10))  # gammal rapport
    await hass.async_block_till_done()
    assert state(hass, switch).state == "on"


async def test_the_engine_switch_ignores_its_own_engine(hass, notify):
    switch, _api, coordinator = await make_switch_with_engine(hass, ENGINE)
    await switch.async_turn_on()
    coordinator.push("RUNNING", dt_util.utcnow() + timedelta(seconds=5))
    await hass.async_block_till_done()
    assert state(hass, switch).state == "on"
