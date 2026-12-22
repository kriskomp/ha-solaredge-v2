"""Optional inverter status."""

from __future__ import annotations

from custom_components.solaredge_v2.coordinator import Options
from custom_components.solaredge_v2.state import merge_status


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


def test_options_cost() -> None:
    assert Options.from_mapping({}, 1).calls_per_poll == 1
    opts = Options.from_mapping({"inverter_status": "poll"}, 1)
    assert opts.calls_per_poll == 2
