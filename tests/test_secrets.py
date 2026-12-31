"""No credential reaches the log, an error message or a URL; silence is info, answers are errors."""

from __future__ import annotations

import json
import logging
import ssl
from typing import Any

from aiohttp import ClientConnectionError
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

from custom_components.solaredge_v2.api.exceptions import SolarEdgeConnectionError
from custom_components.solaredge_v2.api.oauth import TOKEN_URL
from custom_components.solaredge_v2.const import DOMAIN
from custom_components.solaredge_v2.coordinator import _unreachable
from custom_components.solaredge_v2.diagnostics import async_get_config_entry_diagnostics
from tests.test_export import API, NOW, _entry

ACCESS, REFRESH, SECRET = "access-8e4d2c6a1f", "refresh-5a7b9c3d1e", "secret-3f9c1a7e5b"
SECRETS = (ACCESS, REFRESH, SECRET)

OUTAGES = pytest.mark.parametrize(
    ("answer", "level"),
    [
        ({"status": 503, "json": {"title": "down"}}, logging.ERROR),
        ({"exc": ClientConnectionError("Cannot connect")}, logging.INFO),
        ({"exc": TimeoutError()}, logging.INFO),
    ],
    ids=["503", "connection", "timeout"],
)


async def _setup(hass: HomeAssistant, freezer: FrozenDateTimeFactory, valid: float) -> MockConfigEntry:
    freezer.move_to(NOW)
    template = _entry()
    token = {
        "access_token": ACCESS,
        "refresh_token": REFRESH,
        "expires_at": NOW.timestamp() + valid,
        "issued_at": NOW.timestamp() - 200,
    }
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=template.unique_id,
        title=template.title,
        data={**template.data, "client_secret": SECRET, "token": token},
        options=dict(template.options),
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    return entry


async def _fail_twice(
    hass: HomeAssistant, entry: MockConfigEntry, caplog: pytest.LogCaptureFixture, level: int
) -> None:
    coordinator = entry.runtime_data
    for _ in range(2):
        await coordinator.async_poll_now()
        await hass.async_block_till_done()
    assert not coordinator.last_update_success

    diagnostics = json.dumps(await async_get_config_entry_diagnostics(hass, entry), default=str)
    for text in (caplog.text, str(coordinator.last_exception), diagnostics):
        assert not [s for s in SECRETS if s in text]
    name = f"{DOMAIN} 1234567"
    starts = (f"Error fetching {name} data", f"{name} is unavailable")
    outages = [r for r in caplog.records if r.getMessage().startswith(starts)]
    assert [r.levelno for r in outages] == [level]


@OUTAGES
async def test_failed_poll(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
    answer: dict[str, Any],
    level: int,
) -> None:
    caplog.set_level(logging.DEBUG)
    entry = await _setup(hass, freezer, valid=7000)
    aioclient_mock.get(f"{API}/devices", json=[])
    aioclient_mock.get(f"{API}/inverters/telemetry", **answer)

    await _fail_twice(hass, entry, caplog, level)

    calls = [c for c in aioclient_mock.mock_calls if "telemetry" in str(c[1])]
    assert calls
    for _method, url, _data, headers in calls:
        assert not [s for s in SECRETS if s in str(url)]
        assert headers["Authorization"] == f"Bearer {ACCESS}"


@OUTAGES
async def test_failed_token_refresh(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
    answer: dict[str, Any],
    level: int,
) -> None:
    caplog.set_level(logging.DEBUG)
    aioclient_mock.post(TOKEN_URL, **answer)
    entry = await _setup(hass, freezer, valid=-10)

    await _fail_twice(hass, entry, caplog, level)

    assert aioclient_mock.mock_calls
    for _method, url, data, _headers in aioclient_mock.mock_calls:
        assert str(url) == TOKEN_URL  # both secrets travel in the body only
        assert (data["refresh_token"], data["client_secret"]) == (REFRESH, SECRET)


def test_failed_certificate_is_not_silence() -> None:
    err = SolarEdgeConnectionError("x")
    assert not _unreachable(err)
    err.__cause__ = ssl.SSLCertVerificationError()
    assert not _unreachable(err)
    err.__cause__ = TimeoutError()
    assert _unreachable(err)
