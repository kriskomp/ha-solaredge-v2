"""The balance from GET /accounts/credits drives the counter; local counting is the fallback."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.solaredge_v2.const import DOMAIN
from tests.test_export import _setup

URL = "https://monitoringapi.solaredge.com/v2/accounts/credits"


def _body(**changes: Any) -> dict[str, Any]:
    return {
        "tier": "FREE",
        "allocated": 2000,
        "consumed": 343,
        "overageEnabled": False,
        "cycleStart": "2026-10-10T06:33:19.199363Z",
        "cycleEnd": "2026-11-10T06:33:19.199363Z",
        "projectedDepletionDate": "2026-11-20",
        **changes,
    }


async def test_balance_replaces_the_local_counter(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
    tmp_path: Path,
) -> None:
    aioclient_mock.get(URL, json=_body())
    entry = await _setup(hass, freezer, tmp_path)
    await hass.async_block_till_done(wait_background_tasks=True)
    coordinator = entry.runtime_data

    assert coordinator.ledger.used == 343  # the free call itself is not counted
    assert coordinator.credits_remaining == 1657
    assert coordinator.cycle_start == date(2026, 10, 10)
    assert coordinator.cycle_end == date(2026, 11, 10)
    assert coordinator.billing_day == 10
    assert coordinator.credit_source == "solaredge"
    assert not ir.async_get(hass).async_get_issue(DOMAIN, f"credits_depletion_{entry.entry_id}")


async def test_early_depletion_warns_and_exhaustion_pauses(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
    tmp_path: Path,
) -> None:
    aioclient_mock.get(URL, json=_body(consumed=2000, projectedDepletionDate="2026-10-16"))
    entry = await _setup(hass, freezer, tmp_path)
    await hass.async_block_till_done(wait_background_tasks=True)

    assert entry.runtime_data.paused
    assert ir.async_get(hass).async_get_issue(DOMAIN, f"credits_depletion_{entry.entry_id}")


async def test_unreadable_balance_keeps_local_counting(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
    tmp_path: Path,
) -> None:
    aioclient_mock.get(URL, status=403, json={"title": "Forbidden"})
    entry = await _setup(hass, freezer, tmp_path)
    await hass.async_block_till_done(wait_background_tasks=True)
    coordinator = entry.runtime_data

    assert coordinator.balance is None
    assert coordinator.credit_source == "local"
    assert coordinator.credit_limit == 2000


async def test_options_hide_what_solaredge_reports(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
    tmp_path: Path,
) -> None:
    aioclient_mock.get(URL, json=_body())
    entry = await _setup(hass, freezer, tmp_path)
    await hass.async_block_till_done(wait_background_tasks=True)

    form = await hass.config_entries.options.async_init(entry.entry_id)
    fields = {key.schema for key in form["data_schema"].schema}
    assert not fields & {"monthly_credits", "billing_day"}
    assert "2000" in form["description_placeholders"]["api_info"]

    result = await hass.config_entries.options.async_configure(
        form["flow_id"],
        {
            "poll_mode": "fixed",
            "totals": True,
            "alerts": False,
            "overview": False,
            "storage": False,
            "inverter_status": "hourly",
            "lifetime_counter": False,
            "reserve_percent": 10,
            "min_interval": 10,
        },
    )
    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    assert result["data"]["monthly_credits"] == 2000
    assert result["data"]["billing_day"] == 16
