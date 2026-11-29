"""Val av bil för tjänsteanropen – fristående, utan Home Assistant."""

import pytest
from _load import load

sel = load("selection")

A, B = "YV1AAAAAAAAAAAAAA", "YV1BBBBBBBBBBBBBB"


def test_one_car_needs_no_vin():
    assert sel.pick({A: "a"}) == ["a"]
    assert sel.pick({A: "a"}, "") == ["a"]


def test_vin_picks_exactly_that_car_whatever_the_case_and_spaces():
    cars = {A: "a", B: "b"}
    assert sel.pick(cars, B) == ["b"]
    assert sel.pick(cars, f"  {A.lower()} ") == ["a"]


def test_several_cars_without_vin_starts_nothing():
    """Förut startade ett anrop utan VIN förvärmning eller motor på alla bilar."""
    with pytest.raises(sel.SelectionError) as err:
        sel.pick({A: "a", B: "b"})
    assert err.value.key == sel.ERROR_VIN_REQUIRED and err.value.vins == [A, B]


def test_unknown_vin_and_no_cars():
    with pytest.raises(sel.SelectionError) as err:
        sel.pick({A: "a"}, B)
    assert err.value.key == sel.ERROR_NO_SWITCH
    with pytest.raises(sel.SelectionError) as err:
        sel.pick({})
    assert err.value.key == sel.ERROR_NO_SWITCH
