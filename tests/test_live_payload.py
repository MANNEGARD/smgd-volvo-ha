"""Notisdatat för Live Activities – fristående, utan Home Assistant.

Fälten jämförs med companion-appens dokumentation (läst 2026-11-29):
https://companion.home-assistant.io/docs/notifications/live-activities
"""

import re

from _load import load

lp = load("live_payload")

# Fält som dokumentationen beskriver för Live Activities / Live Updates, plus de vanliga notisfälten.
DOCUMENTED = {
    "tag", "live_update", "critical_text", "progress", "progress_max", "chronometer", "when",
    "when_relative", "notification_icon", "notification_icon_color", "color", "background_color",
    "text_color", "progress_bar_color", "progress_bar_direction", "relevance_score", "silent", "url",
    "alert_once", "sticky", "actions",
}

BASE = dict(tag="smgd_volvo_yv1test_climatization", title="Förvärmning · Volvo XC60", message="Klar 07:30",
            accent="#2A6FDB", icon="mdi:air-conditioner")


def running(**extra):
    kw = dict(BASE, end_timestamp=1_800_000_000, remaining_seconds=1800, total_seconds=1800)
    kw.update(extra)
    return lp.running_payload(**kw)


def test_start_has_everything_the_lock_screen_and_dynamic_island_show():
    p = running(action_id="SMGD_VOLVO_STOP_YV1TEST_CLIMATIZATION")
    assert p["title"] == "Förvärmning · Volvo XC60" and p["message"] == "Klar 07:30"
    d = p["data"]
    assert d["live_update"] is True and d["tag"] == BASE["tag"]
    # Nedräkningen tickar på telefonen mot en fast sluttid.
    assert d["chronometer"] is True and d["when"] == 1_800_000_000
    assert "when_relative" not in d
    # Stapeln töms: full vid start.
    assert (d["progress"], d["progress_max"], d["progress_bar_direction"]) == (1800, 1800, "decreasing")
    # Dynamic Islands kompakta läge visar nedräkningen – men bara om critical_text INTE skickas
    # (fältet ersätter nedräkningen där; ägarens önskemål 2026-11-29 är att rutan räknar ned).
    assert "critical_text" not in d
    assert d["notification_icon"] == "mdi:air-conditioner"
    assert d["progress_bar_color"] == d["notification_icon_color"] == d["color"] == "#2A6FDB"
    assert d["background_color"] == lp.BG_COLOR and d["text_color"] == lp.TEXT_COLOR
    assert 0.0 <= d["relevance_score"] <= 1.0
    # Starten ska avisera: inte tyst.
    assert "silent" not in d
    assert d["actions"] == [{"action": "SMGD_VOLVO_STOP_YV1TEST_CLIMATIZATION", "title": "Stoppa",
                             "destructive": True, "icon": "sfsymbols:stop.fill"}]


def test_update_is_silent_and_keeps_the_same_end_time():
    start, update = running()["data"], running(remaining_seconds=900, update=True)["data"]
    assert update["silent"] is True and update["alert_once"] is True
    assert update["when"] == start["when"]  # sluttiden flyttas aldrig av en uppdatering
    assert update["tag"] == start["tag"]  # samma aktivitet uppdateras på plats
    assert (update["progress"], update["progress_max"]) == (900, 1800)
    assert update["relevance_score"] == start["relevance_score"]  # måste skickas varje gång
    assert "critical_text" not in update


def test_progress_is_clamped():
    assert running(remaining_seconds=-5)["data"]["progress"] == 0
    assert running(remaining_seconds=99_999)["data"]["progress"] == 1800
    d = running(remaining_seconds=10, total_seconds=0)["data"]
    assert d["progress_max"] == 1 and d["progress"] == 1


def test_finished_has_no_countdown_and_a_full_bar():
    p = lp.finished_payload(**dict(BASE, message="Klar", accent="#34C759"), short_text="Klar")
    d = p["data"]
    assert p["title"] == "Förvärmning · Volvo XC60" and p["message"] == "Klar"
    assert "chronometer" not in d and "when" not in d and "progress_bar_direction" not in d
    assert (d["progress"], d["progress_max"]) == (1, 1)
    assert d["critical_text"] == "Klar" and d["progress_bar_color"] == "#34C759"
    assert "silent" not in d and "actions" not in d


def test_clear_removes_the_activity():
    assert lp.clear_payload("smgd_volvo_x_engine") == {"message": "clear_notification", "data": {"tag": "smgd_volvo_x_engine"}}


def test_only_documented_fields_are_sent():
    for payload in (running(action_id="A"), running(update=True),
                    lp.finished_payload(**BASE, short_text="Klar")):
        assert set(payload) == {"title", "message", "data"}
        assert set(payload["data"]) <= DOCUMENTED, set(payload["data"]) - DOCUMENTED


def test_tag_format_for_a_real_vin():
    # live_tag() i notifications.py: prefix + VIN (17 tecken) + nyckel, gemener.
    for key in ("climatization", "engine"):
        tag = f"smgd_volvo_{'YV1XZK5V6R1234567'}_{key}".lower()
        assert len(tag) <= lp.TAG_MAX_LENGTH and re.fullmatch(r"[a-z0-9_-]+", tag)
