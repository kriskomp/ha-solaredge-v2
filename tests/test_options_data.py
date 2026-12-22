"""Optional inverter status and the onboard lifetime counter."""

from __future__ import annotations

from datetime import date

from custom_components.solaredge_v2.coordinator import Options
from custom_components.solaredge_v2.state import DayReading, SiteState, merge_status


def _values(*pairs: tuple[str, object]) -> dict:
    return {"values": [{"timestamp": t, "value": v} for t, v in pairs]}


def test_sleeping_zeros_do_not_replace_real_values() -> None:
    body = {
        "inverters": {
            "X": {
                "inverterMode": _values(("t1", "MPPT"), ("t2", None), ("t3", "SLEEPING")),
                "temperature": _values(("t1", 37.6), ("t2", None), ("t3", 0)),
                "powerLimit": _values(("t1", 100), ("t3", 0)),
            }
        }
    }

    status = merge_status({}, body)["X"]

    assert (status["mode"], status["temperature"], status["power_limit"]) == ("SLEEPING", 37.6, 100)
    assert status["temperature_at"] == "t1"
    assert merge_status({"X": status}, {"inverters": {}})["X"] == status


def test_lifetime_counter_grows_with_today_and_over_midnight() -> None:
    day, next_day = date(2026, 12, 22), date(2026, 12, 23)
    state = SiteState(today=DayReading(day=day, energy_wh=50.0))
    state.counter = {"day": day.isoformat(), "wh": 1000.0, "today_wh": 50.0}
    state.today.energy_wh = 80.0

    assert state.lifetime_wh(day, use_counter=True) == 1030.0
    assert state.lifetime_wh(day) is None  # summed history is not there
    state.roll_day(next_day)
    assert state.lifetime_wh(next_day, use_counter=True) == 1030.0


def test_options_cost() -> None:
    assert Options.from_mapping({}, 1).calls_per_poll == 1
    opts = Options.from_mapping({"inverter_status": "poll", "lifetime_counter": True}, 1)
    assert opts.calls_per_poll == 2
    assert opts.daily_fixed_calls > Options.from_mapping({}, 1).daily_fixed_calls


def test_counter_survives_midnight_and_never_drops() -> None:
    state = SiteState(
        today=DayReading(day=date(2026, 12, 22), energy_wh=500.0, power_w=0.0),
        counter={"day": "2026-12-22", "fetched": "2026-12-22", "wh": 1000.0, "today_wh": 100.0},
    )
    assert state.counter_wh(date(2026, 12, 22)) == 1400.0
    state.roll_day(date(2026, 12, 23))
    assert state.counter_wh(date(2026, 12, 23)) == 1400.0
    # due for a new read the next day
    assert state.counter.get("fetched") != "2026-12-23"
