"""QUARTER_HOUR accepts at most 12 h: windows, remembered slots and resync of cut days."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.solaredge_v2.api.models import parse_datetime, parse_telemetry
from custom_components.solaredge_v2.state import SiteState, Totals, summarize_inverters
from tests.test_export import _setup

TZ = ZoneInfo("Europe/Warsaw")
LIMIT = timedelta(hours=12)


def _telemetry(start: datetime, end: datetime) -> dict[str, Any]:
    """1 kW from 05:00 to 20:00 local time, as one inverter."""
    power, energy = [], []
    at = start
    while at < end:
        on = 5 <= at.astimezone(TZ).hour < 20
        stamp = at.astimezone(TZ).isoformat()
        power.append({"timestamp": stamp, "value": 1000.0 if on else 0.0})
        energy.append({"timestamp": stamp, "value": 250.0 if on else 0.0})
        at += timedelta(minutes=15)
    return {
        "inverters": {
            "X": {"power": {"unit": "W", "values": power}, "energy": {"unit": "WH", "values": energy}}
        }
    }


class FakeApi:
    """Strict about the 12 h limit, like SolarEdge."""

    def __init__(self) -> None:
        self.windows: list[tuple[datetime, datetime]] = []

    async def inverter_telemetry(self, _site: Any, start: datetime, end: datetime) -> Any:
        assert end - start <= LIMIT
        assert start.minute % 15 == 0 and start.second == 0
        self.windows.append((start, end))
        return _telemetry(start, end)


async def _poll_day(coordinator: Any, api: FakeApi, times: list[datetime]) -> list[float]:
    state = coordinator.state
    seen = []
    for now in times:
        day = now.astimezone(TZ).date()
        for start, end in coordinator._telemetry_windows(state, now, day):
            body = await api.inverter_telemetry(None, start, end)
            telemetry = parse_telemetry(body, "inverters")
            state.today = summarize_inverters(telemetry, day, state.quarters, state.today)
            state.covered_to = end
        # what .storage would bring back after a restart
        state = coordinator.state = SiteState.from_dict(state.as_dict())
        seen.append(state.today.energy_wh)
    return seen


async def _coordinator(hass, freezer, tmp_path) -> Any:
    entry = await _setup(hass, freezer, tmp_path)
    await hass.async_block_till_done(wait_background_tasks=True)
    entry.runtime_data.state = SiteState()
    await hass.config.async_update(latitude=52.2, longitude=21.0, time_zone="Europe/Warsaw")
    return entry.runtime_data


@pytest.mark.parametrize("day", [date(2026, 6, 21), date(2026, 12, 30), date(2026, 10, 25)])
async def test_whole_day_one_call_per_poll(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
    tmp_path: Path,
    day: date,
) -> None:
    coordinator = await _coordinator(hass, freezer, tmp_path)
    api = FakeApi()
    first = datetime(day.year, day.month, day.day, 4, 7, tzinfo=TZ).astimezone(UTC)
    times = [first + timedelta(minutes=10 * i) for i in range(110)]
    seen = await _poll_day(coordinator, api, times)

    assert len(api.windows) == len(times)
    assert seen == sorted(seen)
    assert seen[-1] == 15_000.0


async def test_gap_is_filled_once(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
    tmp_path: Path,
) -> None:
    coordinator = await _coordinator(hass, freezer, tmp_path)
    api = FakeApi()
    evening = datetime(2026, 6, 21, 21, 0, tzinfo=TZ).astimezone(UTC)
    seen = await _poll_day(coordinator, api, [evening, evening + timedelta(minutes=10)])

    assert len(api.windows) == 3  # gap + poll, then one per poll again
    assert seen == [15_000.0, 15_000.0]


def test_null_never_erases_a_slot_and_correction_replaces_it() -> None:
    start = datetime(2026, 6, 21, 8, tzinfo=UTC)
    day = date(2026, 6, 21)
    quarters: dict = {}
    body = _telemetry(start, start + timedelta(minutes=30))
    summarize_inverters(parse_telemetry(body, "inverters"), day, quarters)
    values = body["inverters"]["X"]["energy"]["values"]
    values[0]["value"], values[1]["value"] = None, 260.0
    reading = summarize_inverters(parse_telemetry(body, "inverters"), day, quarters)
    assert reading.energy_wh == 510.0


def test_cut_day_and_old_storage_read_the_sums_again() -> None:
    day, new_year = date(2026, 12, 31), date(2027, 1, 1)
    totals = Totals(day, 10.0, 100.0, 1000.0, 2026)
    totals.roll(day, 5.0, new_year)
    assert not totals.needs_baseline(new_year) and not totals.needs_prior_years(new_year)

    totals = Totals(day, 10.0, 100.0, 1000.0, 2026)
    totals.roll(day, 5.0, new_year, complete=False)
    assert totals.needs_baseline(new_year) and totals.needs_prior_years(new_year)
    assert totals.prior_years_wh == 1105.0  # still shown until then
    totals.set_empty_baseline(new_year)
    assert not totals.needs_baseline(new_year)

    old = totals.as_dict()
    del old["resync"]
    assert Totals.from_dict(old).resync
    assert Totals.from_dict(totals.as_dict()) == totals


async def test_day_without_final_read_is_incomplete(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
    tmp_path: Path,
) -> None:
    coordinator = await _coordinator(hass, freezer, tmp_path)
    for covered, resync in (("2026-12-30T11:54:00+01:00", True), ("2026-12-30T18:00:00+01:00", False)):
        await _poll_day(coordinator, FakeApi(), [parse_datetime(covered)])
        coordinator.state.totals = Totals(date(2026, 12, 30), 1.0, 1.0, 1.0, 2026)
        coordinator._roll_day(date(2026, 12, 31))
        assert coordinator.state.totals.resync is resync
        assert coordinator.state.quarters == {}
        coordinator.state = SiteState()
