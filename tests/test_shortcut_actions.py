"""Genvägsadresserna för Apple Watch/Siri – tolkning och svarstexter, fristående utan Home Assistant."""

import pytest

from _load import load

sa = load("shortcut_actions")


def test_actions_from_the_address():
    r = sa.parse_request({"action": "toggle_climatization"})
    assert (r.switch_key, r.op, r.vin, r.minutes) == ("climatization", "toggle", None, None)
    r = sa.parse_request({"action": "START_ENGINE", "vin": " yv1abc ", "minutes": "10"})
    assert (r.switch_key, r.op, r.vin, r.minutes) == ("engine", "start", "YV1ABC", 10)


def test_body_overrides_the_address_and_lists_are_unwrapped():
    r = sa.parse_request({"action": ["start_climatization"], "minutes": "20"}, {"minutes": 25})
    assert r.minutes == 25


def test_stop_ignores_minutes():
    assert sa.parse_request({"action": "stop_climatization", "minutes": "20"}).minutes is None


@pytest.mark.parametrize("query", [{}, {"action": "lock"}, {"action": "start_climatization", "minutes": "x"},
                                   {"action": "start_climatization", "minutes": "0"},
                                   {"action": "start_climatization", "minutes": "61"}])
def test_bad_requests_get_a_spoken_reason(query):
    with pytest.raises(sa.ShortcutError) as err:
        sa.parse_request(query)
    assert err.value.status == 400 and err.value.message


def test_toggle_depends_on_the_switch():
    assert sa.resolve_op("toggle", is_on=True) == "stop"
    assert sa.resolve_op("toggle", is_on=False) == "start"
    assert sa.resolve_op("start", is_on=True) == "start"


def test_messages():
    assert sa.success_message("climatization", "start", "07:42") == "Förvärmningen är startad. Klar 07:42."
    assert sa.success_message("engine", "stop", None) == "Motorvärmaren är stoppad."
    assert "flera bilar" in sa.selection_message("vin_required", ["XC60 (YV1A)", "V90 (YV1B)"])


def test_urls():
    base = "https://ha.example/api/webhook/abc"
    assert sa.shortcut_url(base, "toggle_climatization") == f"{base}?action=toggle_climatization"
    assert sa.shortcut_url(base, "start_engine", "YV1B") == f"{base}?action=start_engine&vin=YV1B"
    # Varje adress som visas kan tolkas tillbaka till samma åtgärd.
    for action in sa.ACTIONS:
        assert sa.parse_request({"action": action}).switch_key == sa.ACTIONS[action][0]


def test_body_from_shortcuts():
    # Genvägar skickar tom kropp eller {} när "Text i begäran" är JSON utan fält.
    assert sa.parse_body("") is None and sa.parse_body(None) is None and sa.parse_body("  ") is None
    assert sa.parse_body("{}") == {}
    assert sa.parse_body('{"minutes": 20}') == {"minutes": 20}
    assert sa.parse_body("inte json") is None and sa.parse_body("[1, 2]") is None
    r = sa.parse_request({"action": "start_climatization"}, sa.parse_body("{}"))
    assert (r.switch_key, r.op, r.minutes) == ("climatization", "start", None)
