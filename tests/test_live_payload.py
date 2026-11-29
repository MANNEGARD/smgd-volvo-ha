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

BASE = dict(tag="smgd_volvo_yv1test_climatization", title="Förvärmning", message="Volvo XC60",
            accent="#2A6FDB", icon="mdi:air-conditioner")


def running(**extra):
    kw = dict(BASE, end_timestamp=1_800_000_000, short_text="07:30")
    kw.update(extra)
    return lp.running_payload(**kw)


def test_start_has_everything_the_lock_screen_watch_and_dynamic_island_show():
    p = running(action_id="SMGD_VOLVO_STOP_YV1TEST_CLIMATIZATION")
    assert p["title"] == "Förvärmning" and p["message"] == "Volvo XC60"
    d = p["data"]
    assert d["live_update"] is True and d["tag"] == BASE["tag"]
    # Nedräkningen tickar på enheten mot en fast sluttid.
    assert d["chronometer"] is True and d["when"] == 1_800_000_000
    assert "when_relative" not in d
    # Ingen progress medan nedräkningen går: med progress visar Apple Watch bara en stillastående
    # stapel och procent i stället för nedräkningen (HALiveActivityCompactView i appen 2026.10.3).
    # Utan progress ritar appen nedräkningens egen stapel, som töms av sig själv.
    assert not {"progress", "progress_max", "progress_bar_direction"} & set(d)
    # Sluttiden uppe till höger på låsskärmen och klockan. Dynamic Islands kompakta läge visar
    # ändå nedräkningen: appen prövar chronometer före critical_text (HACompactTrailingView).
    assert d["critical_text"] == "07:30"
    assert d["notification_icon"] == "mdi:air-conditioner"
    assert d["progress_bar_color"] == d["notification_icon_color"] == d["color"] == "#2A6FDB"
    assert d["background_color"] == lp.BG_COLOR and d["text_color"] == lp.TEXT_COLOR
    assert 0.0 <= d["relevance_score"] <= 1.0
    # Starten ska avisera: inte tyst.
    assert "silent" not in d
    assert d["actions"] == [{"action": "SMGD_VOLVO_STOP_YV1TEST_CLIMATIZATION", "title": "Stoppa",
                             "destructive": True, "icon": "sfsymbols:stop.fill"}]


def test_start_without_stop_button():
    assert "actions" not in running()["data"]


def test_finished_has_no_countdown_and_a_full_bar():
    p = lp.finished_payload(**dict(BASE, accent="#34C759"), short_text="Klar")
    d = p["data"]
    assert p["title"] == "Förvärmning" and p["message"] == "Volvo XC60"
    assert "chronometer" not in d and "when" not in d and "progress_bar_direction" not in d
    assert (d["progress"], d["progress_max"]) == (1, 1)
    assert d["critical_text"] == "Klar" and d["progress_bar_color"] == "#34C759"
    assert "silent" not in d and "actions" not in d


def test_clear_removes_the_activity():
    assert lp.clear_payload("smgd_volvo_x_engine") == {"message": "clear_notification", "data": {"tag": "smgd_volvo_x_engine"}}


def test_only_documented_fields_are_sent():
    for payload in (running(action_id="A"), running(),
                    lp.finished_payload(**BASE, short_text="Klar")):
        assert set(payload) == {"title", "message", "data"}
        assert set(payload["data"]) <= DOCUMENTED, set(payload["data"]) - DOCUMENTED


def test_tag_format_for_a_real_vin():
    # live_tag() i notifications.py: prefix + VIN (17 tecken) + nyckel, gemener.
    for key in ("climatization", "engine"):
        tag = f"smgd_volvo_{'YV1XZK5V6R1234567'}_{key}".lower()
        assert len(tag) <= lp.TAG_MAX_LENGTH and re.fullmatch(r"[a-z0-9_-]+", tag)
