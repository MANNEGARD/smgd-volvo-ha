"""Förvärmningen slås av när motorn startar – fristående, utan Home Assistant."""

from datetime import datetime, timedelta, timezone

from _load import load

er = load("engine_rule")

START = datetime(2026, 11, 29, 6, 0, tzinfo=timezone.utc)


def test_a_new_engine_start_after_the_climatization_started():
    assert er.engine_started("STOPPED", "RUNNING", START + timedelta(minutes=5), START)
    assert er.engine_started(None, "running", None, START)  # utan tidsstämpel räcker övergången


def test_no_transition_no_stop():
    assert not er.engine_started("RUNNING", "RUNNING", START + timedelta(minutes=5), START)
    assert not er.engine_started("STOPPED", "STOPPED", START + timedelta(minutes=5), START)
    assert not er.engine_started("RUNNING", "STOPPED", START + timedelta(minutes=5), START)


def test_an_old_report_never_stops_it():
    # T.ex. "kör" från körningen innan bilen parkerades, som dyker upp först nu.
    assert not er.engine_started("STOPPED", "RUNNING", START - timedelta(minutes=1), START)
