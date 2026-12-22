"""The get_account_credits test action: free call, errors returned as data."""

from __future__ import annotations

from pathlib import Path

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.solaredge_v2.const import DOMAIN
from tests.test_export import _setup

URL = "https://monitoringapi.solaredge.com/v2/accounts/credits"


async def _call(hass: HomeAssistant) -> dict:
    return await hass.services.async_call(
        DOMAIN, "get_account_credits", {}, blocking=True, return_response=True
    )


async def test_returns_balance_without_counting(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
    tmp_path: Path,
) -> None:
    entry = await _setup(hass, freezer, tmp_path)
    used = entry.runtime_data.ledger.used
    aioclient_mock.get(URL, json={"consumed": 5, "remaining": 1995})

    result = await _call(hass)

    assert result["solaredge"] == {"consumed": 5, "remaining": 1995}
    assert result["local"]["used"] == used == entry.runtime_data.ledger.used


async def test_returns_http_error(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
    tmp_path: Path,
) -> None:
    await _setup(hass, freezer, tmp_path)
    aioclient_mock.get(URL, status=403, json={"title": "Forbidden"})

    result = await _call(hass)

    assert result["error"]["status"] == 403
    assert "solaredge" not in result
