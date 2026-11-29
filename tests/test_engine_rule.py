"""Förvärmningen slås av när motorn startar – fristående, utan Home Assistant."""

from datetime import datetime, timedelta, timezone

from _load import load

er = load("engine_rule")

START = datetime(2026, 11, 29, 6, 0, tzinfo=timezone.utc)


def test_a_new_engine_start_after_the_climatization_started():
    assert er.engine_started("STOPPED", "RUNNING", START + timedelta(minutes=5), START)
    assert er.engine_started("STOPPED", "running", None, START)  # utan tidsstämpel räcker övergången


def test_running_reported_after_the_start_counts_even_without_a_seen_transition():
    # Efter en omstart (eller den omladdning som 0.1.9 gjorde var fjärde minut) är förra läget okänt
    # eller redan "kör" – bilens tidsstämpel avgör ändå.
    assert er.engine_started(None, "RUNNING", START + timedelta(minutes=5), START)
    assert er.engine_started("RUNNING", "RUNNING", START + timedelta(minutes=5), START)


def test_without_a_timestamp_an_unknown_previous_state_does_not_stop_it():
    assert not er.engine_started(None, "RUNNING", None, START)
    assert not er.engine_started("RUNNING", "RUNNING", None, START)


def test_not_running_never_stops_it():
    assert not er.engine_started("STOPPED", "STOPPED", START + timedelta(minutes=5), START)
    assert not er.engine_started("RUNNING", "STOPPED", START + timedelta(minutes=5), START)


def test_an_old_report_never_stops_it():
    # T.ex. "kör" från körningen innan bilen parkerades, som dyker upp först nu.
    assert not er.engine_started("STOPPED", "RUNNING", START - timedelta(minutes=1), START)
