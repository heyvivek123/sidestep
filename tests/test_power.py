"""When low power mode is on."""

from types import SimpleNamespace

import pytest

from sidestep.power import Power


@pytest.fixture
def power():
    return Power(SimpleNamespace(config={"power": {}}, battery=None))


def battery(power, percent, charging=False):
    power.engine.battery = {"percent": percent, "charging": charging}


def test_it_is_off_until_asked_for(power):
    battery(power, 3)
    assert not power.low
    power.change({"on": True})
    assert power.low and power.why() == "hand"
    power.change({"on": False})
    assert not power.low


def test_a_low_battery_turns_it_on_until_it_charges(power):
    power.change({"battery": True, "below": 30})
    assert not power.low  # no battery at all
    for percent, charging, low in ((31, False, False), (30, False, True), (4, False, True), (4, True, False), (80, False, False)):
        battery(power, percent, charging)
        assert power.low is low, (percent, charging)


@pytest.mark.parametrize("begin, end, inside, outside", (
    ("09:00", "17:30", ("09:00", "12:00", "17:29"), ("08:59", "17:30", "23:00", "00:00")),
    ("22:00", "07:00", ("22:00", "23:59", "00:00", "06:59"), ("07:00", "12:00", "21:59")),
))
def test_the_schedule_also_goes_past_midnight(power, begin, end, inside, outside):
    power.change({"schedule": True, "from": begin, "to": end})
    assert all(power.why(now) == "schedule" for now in inside)
    assert not any(power.why(now) for now in outside)


def test_turning_it_off_holds_until_the_reason_has_passed(power):
    battery(power, 10)
    power.change({"battery": True})
    power.change({"on": False})
    assert not power.low and power.view()["refused"]
    battery(power, 9)
    assert not power.low
    battery(power, 9, charging=True)
    assert not power.low and not power.view()["refused"]
    battery(power, 9)
    assert power.why() == "battery"
    power.change({"on": False})
    power.change({"below": 40})  # changing the rule means it is wanted
    assert power.low


def test_only_sensible_choices_are_kept(power):
    for wrong in ({"from": "25:00"}, {"to": "7"}, {"from": "07:00"}, {"below": "much"}, {"other": 1}):
        with pytest.raises(ValueError):
            power.change(wrong)
    power.change({"below": 400})
    assert power.settings["below"] == 95 and power.settings["from"] == "22:00"
