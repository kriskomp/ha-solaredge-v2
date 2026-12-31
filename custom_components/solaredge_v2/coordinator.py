"""Polling, credit accounting and caching for one SolarEdge site.

Rules this coordinator follows:

* Only poll between sunrise and sunset (+ one final read after sunset).
* One credit per poll by default: the QUARTER_HOUR inverter telemetry gives
  power, today's energy, peak, voltage, current and frequency in one call.
* Month / year / lifetime totals cost one extra call per day.
* The credit balance comes from SolarEdge (free); a local count is the fallback.
* The state is saved to .storage after every poll. A restart or reload shows
  the cached values immediately and the next poll happens at
  ``last poll + interval``, never right away.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta, tzinfo
import json
import os
import ssl
from typing import Any

from aiohttp import ClientError, ClientSSLError
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import (
    ConfigEntryAuthFailed,
    HomeAssistantError,
    ServiceValidationError,
)
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_point_in_utc_time
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailed,
    UpdateFailedUnreachable,
)
from homeassistant.util import dt as dt_util

from .api import (
    Series,
    SiteMetadata,
    SolarEdgeAuthenticationError,
    SolarEdgeClient,
    SolarEdgeConnectionError,
    SolarEdgeCreditLimitError,
    SolarEdgeError,
    SolarEdgeOAuthError,
    SolarEdgeRateLimitError,
    TokenSet,
    parse_telemetry,
    refresh_tokens,
)
from .api.models import to_watt_hours
from .budget import (
    MODE_ADAPTIVE,
    MODE_FIXED,
    Balance,
    Ledger,
    adaptive_interval,
    cycle_bounds,
    fixed_interval,
    projected_cycle_use,
)
from .const import (
    CONF_ALERTS,
    CONF_BILLING_CONFIRMED,
    CONF_BILLING_DAY,
    CONF_GRANTED_AT,
    CONF_INITIAL,
    CONF_INVERTER_STATUS,
    CONF_MIN_INTERVAL,
    CONF_MONTHLY_CREDITS,
    CONF_OVERVIEW,
    CONF_POLL_MODE,
    CONF_RESERVE_PERCENT,
    CONF_SITE_ID,
    CONF_STORAGE,
    CONF_TOKEN,
    CONF_TOTALS,
    CONSENT_WARNING,
    DEFAULT_MIN_INTERVAL,
    DEFAULT_MONTHLY_CREDITS,
    DEFAULT_RESERVE_PERCENT,
    DOMAIN,
    EXPORT_FILE,
    EXPORT_MAX_DAYS,
    EXPORT_RATE_LIMIT_RETRIES,
    EXPORT_RATE_LIMIT_WAIT,
    GRANT_MONTHS,
    ISSUE_BILLING_DAY,
    ISSUE_CONSENT,
    ISSUE_CREDITS,
    ISSUE_DEPLETION,
    LOGGER,
    SITE_REFRESH,
    STATUS_HOURLY,
    STATUS_OFF,
    STATUS_POLL,
    STORAGE_VERSION,
    TOKEN_KEEPALIVE,
)
from .solar import longest_window_minutes, poll_window
from .state import SiteState, merge_quarters, merge_status, summarize_inverters

ACCESS_TOKEN_MARGIN = 300  # seconds
STATUS_EVERY = timedelta(minutes=55)  # "hourly", with room for timer jitter
STATUS_WINDOW = timedelta(hours=3)
TELEMETRY_WINDOW = timedelta(hours=11, minutes=30)  # QUARTER_HOUR: 12 h at most
TELEMETRY_OVERLAP = timedelta(hours=1)  # late uploads, and light before sunrise
FINAL_POLL_SLACK = timedelta(minutes=5)
MIN_DELAY = timedelta(seconds=5)


def _unreachable(err: SolarEdgeError) -> bool:
    """True when nothing answered; an HTTP status or a failed certificate check is an answer."""
    return (
        isinstance(err, SolarEdgeConnectionError)
        and isinstance(err.__cause__, TimeoutError | ClientError)
        and not isinstance(err.__cause__, ClientSSLError | ssl.SSLError)
    )


def _quarter(moment: datetime) -> datetime:
    """The start of the 15-minute slot ``moment`` is in, in UTC."""
    moment = moment.astimezone(UTC)
    return moment.replace(minute=moment.minute // 15 * 15, second=0, microsecond=0)


@dataclass(frozen=True, slots=True)
class Options:
    """Polling options of one entry."""

    mode: str
    monthly_credits: int
    billing_day: int
    reserve_percent: float
    min_interval: float
    totals: bool
    alerts: bool
    overview: bool
    storage: bool
    inverter_status: str

    @classmethod
    def from_mapping(cls, options: dict[str, Any], default_billing_day: int) -> Options:
        """Read options with defaults."""
        return cls(
            mode=options.get(CONF_POLL_MODE, MODE_FIXED),
            monthly_credits=int(options.get(CONF_MONTHLY_CREDITS, DEFAULT_MONTHLY_CREDITS)),
            billing_day=int(options.get(CONF_BILLING_DAY, default_billing_day)),
            reserve_percent=float(options.get(CONF_RESERVE_PERCENT, DEFAULT_RESERVE_PERCENT)),
            min_interval=float(options.get(CONF_MIN_INTERVAL, DEFAULT_MIN_INTERVAL)),
            totals=bool(options.get(CONF_TOTALS, True)),
            alerts=bool(options.get(CONF_ALERTS, False)),
            overview=bool(options.get(CONF_OVERVIEW, False)),
            storage=bool(options.get(CONF_STORAGE, False)),
            inverter_status=options.get(CONF_INVERTER_STATUS, STATUS_OFF),
        )

    @property
    def calls_per_poll(self) -> int:
        """Credits one daytime poll costs."""
        return (
            1
            + int(self.overview)
            + int(self.storage)
            + int(self.inverter_status == STATUS_POLL)
        )

    @property
    def daily_fixed_calls(self) -> float:
        """Credits spent once a day or less, averaged per day."""
        # site + devices once a week, previous-years sum once a year
        return int(self.totals) + int(self.alerts) + 2 / 7 + 1 / 365


def default_billing_day(entry: ConfigEntry) -> int:
    """The developer account's cycle usually starts on the day the app was created."""
    granted = entry.data.get(CONF_GRANTED_AT)
    if granted:
        parsed = dt_util.parse_datetime(granted)
        if parsed:
            return parsed.day
    return 1


def add_months(moment: datetime, months: int) -> datetime:
    """Same day-of-month N months later (clamped)."""
    index = moment.year * 12 + moment.month - 1 + months
    year, month = divmod(index, 12)
    month += 1
    day = moment.day
    while True:
        try:
            return moment.replace(year=year, month=month, day=day)
        except ValueError:
            day -= 1


def _read_export(path: str) -> dict[str, Any]:
    """The export file, or an empty dict when there is none yet."""
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except FileNotFoundError:
        return {}
    return data if isinstance(data, dict) else {}


def _write_export(path: str, data: dict[str, Any]) -> None:
    """Replace the export file in one step, so a crash never leaves half a file."""
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def _blocks(missing: list[date], size: int) -> list[tuple[date, date]]:
    """Runs of consecutive missing days, cut into blocks of at most ``size`` days."""
    blocks: list[tuple[date, date]] = []
    for day in missing:
        if (
            blocks
            and day == blocks[-1][1] + timedelta(days=1)
            and (day - blocks[-1][0]).days < size
        ):
            blocks[-1] = (blocks[-1][0], day)
        else:
            blocks.append((day, day))
    return blocks


class SolarEdgeCoordinator(DataUpdateCoordinator[SiteState]):
    """Owns the API client, the token, the credit ledger and the poll schedule."""

    config_entry: SolarEdgeConfigEntry

    def __init__(self, hass: HomeAssistant, entry: SolarEdgeConfigEntry) -> None:
        """Prepare; nothing is fetched until async_initialize."""
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {entry.data[CONF_SITE_ID]}",
            update_interval=None,
            always_update=True,
        )
        self.site_id = str(entry.data[CONF_SITE_ID])
        self.options_source = dict(entry.options)
        self.options = Options.from_mapping(self.options_source, default_billing_day(entry))
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}", private=True
        )
        self._token: TokenSet = TokenSet.from_dict(entry.data[CONF_TOKEN])
        self._token_lock = asyncio.Lock()
        self._export_lock = asyncio.Lock()
        self.client = SolarEdgeClient(
            async_get_clientsession(hass), self._access_token, on_send=self._count_call
        )
        self.state = SiteState()
        self.ledger = Ledger(cycle_start=date.today())
        self.balance: Balance | None = None
        self._synced = False  # the balance on screen is from the last try
        self.interval_minutes: float | None = None
        self.next_poll: datetime | None = None
        self._unsub_poll: CALLBACK_TYPE | None = None
        self._unsub_midnight: CALLBACK_TYPE | None = None

    # ------------------------------------------------------------------ setup

    async def async_initialize(self) -> None:
        """Restore the cache (no API call) and start the schedule."""
        raw = await self._async_load_cache()
        stored_token = raw.get("token")
        if isinstance(stored_token, dict):
            try:
                candidate = TokenSet.from_dict(stored_token)
            except (KeyError, TypeError, ValueError) as err:
                LOGGER.warning("Ignoring the cached token (unreadable: %s)", err)
            else:
                if candidate.issued_at > self._token.issued_at:
                    self._token = candidate
        if stored_balance := raw.get("balance"):
            try:
                self.balance = Balance.from_dict(stored_balance)
                self._synced = bool(raw.get("synced", True))
            except (KeyError, TypeError, ValueError) as err:
                LOGGER.warning("Ignoring the cached credit balance: %s", err)
        today = self.today()
        try:
            data = raw.get("ledger")
            if data and self._cycle_running():
                self.ledger = Ledger(
                    date.fromisoformat(data["cycle_start"]),
                    int(data.get("used", 0)),
                    bool(data.get("exhausted", False)),
                )
            else:
                self.ledger = Ledger.from_dict(data, today, self.billing_day)
        except (KeyError, TypeError, ValueError) as err:
            LOGGER.warning("Credit counter in .storage unreadable (%s); starting from 0", err)
            self.ledger = Ledger.from_dict(None, today, self.billing_day)
        try:
            self.state = SiteState.from_dict(raw.get("state"))
        except (KeyError, TypeError, ValueError, AttributeError) as err:
            LOGGER.warning("Cached readings in .storage unreadable (%s); starting empty", err)
            self.state = SiteState()

        initial = self.config_entry.data.get(CONF_INITIAL)
        if initial:
            if not self.state.site and initial.get("site"):
                self.state.site = initial["site"]
                self.state.site_fetched = dt_util.utcnow()
            self.ledger.used += int(initial.get("calls", 0))
            data = {k: v for k, v in self.config_entry.data.items() if k != CONF_INITIAL}
            self.hass.config_entries.async_update_entry(self.config_entry, data=data)
            await self.async_save()

        if self.state.today is not None:
            self._roll_day(today)
        self.async_set_updated_data(self.state)
        self._check_consent()
        self._check_billing_day()
        self._schedule_midnight()
        self.schedule_next_poll()
        if self.balance is None:
            # Free call, in the background so setup never waits for SolarEdge.
            self.config_entry.async_create_background_task(
                self.hass, self._async_sync_and_publish(), f"{DOMAIN} credits"
            )

    async def async_shutdown(self) -> None:
        """Cancel timers and save."""
        await super().async_shutdown()
        self._cancel_timers()
        await self.async_save()

    def _cancel_timers(self) -> None:
        if self._unsub_poll:
            self._unsub_poll()
            self._unsub_poll = None
        if self._unsub_midnight:
            self._unsub_midnight()
            self._unsub_midnight = None

    async def _async_load_cache(self) -> dict[str, Any]:
        """Read .storage; a missing or broken file means "start without a cache"."""
        try:
            raw = await self._store.async_load()
        except Exception as err:  # never block setup on a bad cache
            LOGGER.warning("Could not read the SolarEdge cache, starting without it: %s", err)
            return {}
        return raw if isinstance(raw, dict) else {}

    def _snapshot(self) -> dict[str, Any]:
        return {
            "token": self._token.as_dict(),
            "ledger": self.ledger.as_dict(),
            "balance": self.balance.as_dict() if self.balance else None,
            "synced": self._synced,
            "state": self.state.as_dict(),
        }

    async def async_save(self) -> None:
        """Write token, ledger and state to .storage immediately."""
        try:
            await self._store.async_save(self._snapshot())
        except Exception as err:  # a failed write must not break polling
            LOGGER.warning("Could not write the SolarEdge cache: %s", err)

    @callback
    def save_soon(self) -> None:
        """Save within a second (or when Home Assistant stops) without waiting."""
        self._store.async_delay_save(self._snapshot, 1)

    # ------------------------------------------------------------------ site

    @property
    def metadata(self) -> SiteMetadata | None:
        """Parsed /sites/{id}."""
        if not self.state.site:
            return None
        try:
            return SiteMetadata.from_api(self.state.site)
        except (KeyError, ValueError, TypeError):
            return None

    @property
    def site_tz(self) -> tzinfo:
        """The site's time zone (falls back to Home Assistant's)."""
        meta = self.metadata
        zone = dt_util.get_time_zone(meta.timezone) if meta and meta.timezone else None
        return zone or dt_util.get_default_time_zone()

    @property
    def location(self) -> tuple[float, float]:
        """Site coordinates (falls back to Home Assistant's home)."""
        meta = self.metadata
        if meta and meta.latitude is not None and meta.longitude is not None:
            return meta.latitude, meta.longitude
        return self.hass.config.latitude, self.hass.config.longitude

    def today(self) -> date:
        """Today at the site."""
        return dt_util.utcnow().astimezone(self.site_tz).date()

    def local_midnight(self, day: date) -> datetime:
        """00:00 of a day at the site, as an aware datetime."""
        return datetime.combine(day, time(0), tzinfo=self.site_tz)

    # ------------------------------------------------------------------ token

    async def _access_token(self) -> str:
        async with self._token_lock:
            if self._token.valid_for() > ACCESS_TOKEN_MARGIN:
                return self._token.access_token
            await self._refresh_token_locked()
            return self._token.access_token

    async def _refresh_token_locked(self) -> None:
        data = self.config_entry.data
        try:
            new = await refresh_tokens(
                async_get_clientsession(self.hass),
                data["client_id"],
                data["client_secret"],
                self._token.refresh_token,
            )
        except SolarEdgeOAuthError as err:
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN, translation_key="auth_failed"
            ) from err
        # The old refresh token is dead now: persist the new one before anything else.
        self._token = new
        await self.async_save()
        LOGGER.debug("SolarEdge token refreshed for site %s", self.site_id)

    async def async_keep_token_alive(self) -> None:
        """Refresh tokens die after 30 days unused (e.g. while credits are exhausted)."""
        age = dt_util.utcnow().timestamp() - self._token.issued_at
        if age < TOKEN_KEEPALIVE.total_seconds():
            return
        async with self._token_lock:
            try:
                await self._refresh_token_locked()
            except ConfigEntryAuthFailed:
                self.config_entry.async_start_reauth(self.hass)
            except SolarEdgeError as err:
                LOGGER.warning("Token keep-alive failed: %s", err)

    # ------------------------------------------------------------------ credits

    @callback
    def _count_call(self, path: str) -> None:
        self.ledger.used += 1
        self.save_soon()  # a crash mid-poll must not lose the count
        LOGGER.debug("API call %s (credits used: %s)", path, self.ledger.used)

    def _cycle_running(self) -> bool:
        """SolarEdge told us the cycle and it has not ended yet."""
        return self.balance is not None and dt_util.utcnow() < self.balance.cycle_end

    def _limit(self, options: Options) -> int:
        """Credits of the plan. Paid overage is never planned for."""
        if self.balance and self.balance.allocated is not None:
            return self.balance.allocated
        return options.monthly_credits

    @property
    def credit_limit(self) -> int:
        """Credits per cycle."""
        return self._limit(self.options)

    @property
    def credit_source(self) -> str:
        """Where the numbers on screen come from."""
        return "solaredge" if self._synced else "local"

    @property
    def billing_day(self) -> int:
        """Day of the month the cycle starts, from SolarEdge when known."""
        if self.balance:
            return self.balance.cycle_start.astimezone(self.site_tz).day
        return self.options.billing_day

    @property
    def credits_remaining(self) -> int:
        """Credits left in the cycle."""
        return max(0, self.credit_limit - self.ledger.used)

    @property
    def cycle_start(self) -> date:
        """First day of the current billing cycle."""
        if self._cycle_running():
            return self.balance.cycle_start.astimezone(self.site_tz).date()
        return self.ledger.cycle_start

    @property
    def cycle_end(self) -> date:
        """First day of the next billing cycle."""
        if self._cycle_running():
            return self.balance.cycle_end.astimezone(self.site_tz).date()
        return cycle_bounds(self.today(), self.billing_day)[1]

    def _roll_cycle(self, today: date) -> bool:
        """Reset the local counter; SolarEdge's cycle ends at a time, not at midnight."""
        if self._cycle_running():
            return False
        return self.ledger.roll(today, self.billing_day)

    async def async_sync_credits(self) -> None:
        """Take the balance from SolarEdge (free); keep counting locally if it fails."""
        try:
            body = await self.client.account_credits()
            balance = Balance.from_api(body, dt_util.utcnow())
        except Exception as err:
            LOGGER.debug("Credit balance not available, counting locally: %s", err)
            self._synced = False
            return
        self.balance = balance
        self._synced = True
        start = balance.cycle_start.astimezone(self.site_tz).date()
        self.ledger.cycle_start = start
        self.ledger.used = balance.consumed
        if balance.allocated is not None:
            self.ledger.exhausted = balance.consumed >= balance.allocated
        if not self.ledger.exhausted:
            ir.async_delete_issue(self.hass, DOMAIN, self._issue(ISSUE_CREDITS))
        self._check_billing_day()
        self._check_depletion()
        self.save_soon()

    async def _async_sync_and_publish(self) -> None:
        await self.async_sync_credits()
        self.schedule_next_poll()
        self.async_update_listeners()

    def _check_depletion(self) -> None:
        balance = self.balance
        if balance and balance.depletion and balance.depletion < self.cycle_end:
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                self._issue(ISSUE_DEPLETION),
                is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key=ISSUE_DEPLETION,
                translation_placeholders={
                    "date": balance.depletion.strftime("%d.%m.%Y"),
                    "reset": self.cycle_end.strftime("%d.%m.%Y"),
                },
            )
        else:
            ir.async_delete_issue(self.hass, DOMAIN, self._issue(ISSUE_DEPLETION))

    @property
    def paused(self) -> bool:
        """No credits left for another poll in this cycle."""
        return self.ledger.exhausted or self.credits_remaining < self.options.calls_per_poll

    async def async_set_credits_used(self, used: int) -> None:
        """Correct the local counter from the developer portal."""
        self.ledger.used = max(0, used)
        if self.ledger.used < self.credit_limit:
            self.ledger.exhausted = False
            ir.async_delete_issue(self.hass, DOMAIN, self._issue(ISSUE_CREDITS))
        self._synced = False
        await self.async_save()
        self.schedule_next_poll()
        self.async_update_listeners()

    def _windows_until_cycle_end(self, today: date) -> list[float]:
        lat, lon = self.location
        end = self.cycle_end
        days = (end - today).days
        return [
            poll_window(lat, lon, today + timedelta(days=i)).minutes for i in range(1, days)
        ]

    def daily_calls(self, options: Options | None = None) -> float:
        """Credits a day spent besides the polls themselves."""
        opts = options or self.options
        calls = opts.daily_fixed_calls
        if opts.inverter_status == STATUS_HOURLY:
            lat, lon = self.location
            today = self.today()
            minutes = (
                poll_window(lat, lon, today).minutes
                if opts.mode == MODE_ADAPTIVE
                else longest_window_minutes(lat, lon, today.year)
            )
            calls += int(minutes // 60) + 1
        return calls

    def compute_interval(self, options: Options | None = None) -> float | None:
        """Minutes between daytime polls; None while paused."""
        opts = options or self.options
        if options is None and self.paused:
            return None
        lat, lon = self.location
        today = self.today()
        if opts.mode == MODE_ADAPTIVE:
            remaining_today = poll_window(lat, lon, today).remaining_minutes(dt_util.utcnow())
            return adaptive_interval(
                monthly_credits=self._limit(opts),
                reserve_percent=opts.reserve_percent,
                used=self.ledger.used,
                calls_per_poll=opts.calls_per_poll,
                daily_fixed_calls=self.daily_calls(opts),
                remaining_today_minutes=remaining_today,
                future_window_minutes=self._windows_until_cycle_end(today),
                min_interval=opts.min_interval,
            )
        return fixed_interval(
            monthly_credits=self._limit(opts),
            reserve_percent=opts.reserve_percent,
            calls_per_poll=opts.calls_per_poll,
            daily_fixed_calls=self.daily_calls(opts),
            longest_window_minutes=longest_window_minutes(lat, lon, today.year),
            min_interval=opts.min_interval,
        )

    def projected_use(self, options: Options | None = None) -> int | None:
        """Credits the cycle will end with at the current pace."""
        opts = options or self.options
        interval = self.compute_interval(options)
        if interval is None:
            return self.ledger.used
        lat, lon = self.location
        today = self.today()
        return projected_cycle_use(
            used=self.ledger.used,
            interval=interval,
            calls_per_poll=opts.calls_per_poll,
            daily_fixed_calls=self.daily_calls(opts),
            remaining_today_minutes=poll_window(lat, lon, today).remaining_minutes(
                dt_util.utcnow()
            ),
            future_window_minutes=self._windows_until_cycle_end(today),
        )

    # ------------------------------------------------------------------ schedule

    @callback
    def schedule_next_poll(self) -> None:
        """Arm the timer for the next poll (or for the cycle reset while paused)."""
        if self._unsub_poll:
            self._unsub_poll()
            self._unsub_poll = None
        self.interval_minutes = self.compute_interval()
        if self.interval_minutes is None:
            self.next_poll = None  # midnight handler re-arms after the cycle resets
            return
        self.next_poll = self._next_poll_time(dt_util.utcnow(), self.interval_minutes)
        self._unsub_poll = async_track_point_in_utc_time(
            self.hass, self._handle_poll_timer, self.next_poll
        )

    def _next_poll_time(self, now: datetime, interval: float) -> datetime:
        lat, lon = self.location
        today = now.astimezone(self.site_tz).date()
        window = poll_window(lat, lon, today)
        last = self.state.last_poll
        step = timedelta(minutes=interval)

        def next_day_start() -> datetime:
            for i in range(1, 370):
                start = poll_window(lat, lon, today + timedelta(days=i)).start
                if start is not None:
                    return start
            return now + timedelta(days=1)

        if self.state.today is None:
            # Fresh install: get something on screen right away (but never retry faster
            # than the interval if that first poll failed).
            when = now if last is None else max(now, last + step)
        elif window.start is None or window.end is None:
            when = next_day_start()
        elif now < window.start:
            when = window.start
        elif now <= window.end:
            due = last + step if last else now
            if due <= window.end:
                when = due
            elif last is None or last < window.end - FINAL_POLL_SLACK:
                when = window.end  # final read of the day
            else:
                when = next_day_start()
        elif last is None or last < window.end - FINAL_POLL_SLACK:
            when = now  # the final read of today was missed (e.g. HA was off)
        else:
            when = next_day_start()
        return max(when, now + MIN_DELAY)

    async def _handle_poll_timer(self, _now: datetime) -> None:
        self._unsub_poll = None
        await self.async_refresh()
        self.schedule_next_poll()
        self.async_update_listeners()

    async def async_poll_now(self) -> None:
        """Poll immediately (action ``solaredge_v2.refresh``)."""
        if self.paused:
            raise UpdateFailed(translation_domain=DOMAIN, translation_key="credits_exhausted")
        await self.async_refresh()
        self.schedule_next_poll()
        self.async_update_listeners()

    def _schedule_midnight(self) -> None:
        if self._unsub_midnight:
            self._unsub_midnight()
        midnight = self.local_midnight(self.today() + timedelta(days=1)) + timedelta(seconds=5)
        self._unsub_midnight = async_track_point_in_utc_time(
            self.hass, self._handle_midnight, midnight.astimezone(UTC)
        )

    async def _handle_midnight(self, _now: datetime) -> None:
        self._unsub_midnight = None
        today = self.today()
        if self._roll_cycle(today):
            ir.async_delete_issue(self.hass, DOMAIN, self._issue(ISSUE_CREDITS))
        self._roll_day(today)
        await self.async_keep_token_alive()
        await self.async_sync_credits()
        await self.async_save()
        self._check_consent()
        self._schedule_midnight()
        self.schedule_next_poll()
        self.async_set_updated_data(self.state)

    # ------------------------------------------------------------------ poll

    async def _async_update_data(self) -> SiteState:
        state = self.state
        now = dt_util.utcnow()
        today = now.astimezone(self.site_tz).date()
        self._roll_cycle(today)
        self._roll_day(today)
        if self.ledger.exhausted:
            await self.async_sync_credits()  # free; the plan may have been upgraded
        if self.ledger.exhausted:
            raise UpdateFailed(translation_domain=DOMAIN, translation_key="credits_exhausted")
        state.last_poll = now
        try:
            await self._poll(state, now, today)
            state.last_success = now
        except ConfigEntryAuthFailed:
            raise
        except SolarEdgeAuthenticationError as err:
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN, translation_key="auth_failed"
            ) from err
        except SolarEdgeCreditLimitError as err:
            self.ledger.exhausted = True
            self.ledger.used = max(self.ledger.used, self.credit_limit)
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                self._issue(ISSUE_CREDITS),
                is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key=ISSUE_CREDITS,
                translation_placeholders={"reset": self.cycle_end.strftime("%d.%m.%Y")},
            )
            raise UpdateFailed(
                translation_domain=DOMAIN, translation_key="credits_exhausted"
            ) from err
        except SolarEdgeRateLimitError as err:
            raise UpdateFailed(translation_domain=DOMAIN, translation_key="rate_limited") from err
        except SolarEdgeError as err:
            # No answer at all is logged as info, a refusal or a TLS failure as an error.
            failure = UpdateFailedUnreachable if _unreachable(err) else UpdateFailed
            raise failure(
                translation_domain=DOMAIN,
                translation_key="update_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        finally:
            # After a refusal the local "exhausted" mark stands until the next look.
            if not self.ledger.exhausted:
                await self.async_sync_credits()
            await self.async_save()
        return state

    def _roll_day(self, today: date) -> None:
        """Start a new day; a day not read to its end gets its sums from the API."""
        state = self.state
        if state.today is None:
            return
        end = poll_window(*self.location, state.today.day).end
        complete = end is None or (
            state.covered_to is not None and state.covered_to >= end - FINAL_POLL_SLACK
        )
        state.roll_day(today, complete=complete)

    def _telemetry_windows(
        self, state: SiteState, now: datetime, today: date
    ) -> list[tuple[datetime, datetime]]:
        """What to request, oldest first: the last hours, preceded by any gap in today's slots.

        Normally one window (one credit). Starts are on a quarter so no slot is cut.
        """
        midnight = self.local_midnight(today).astimezone(UTC)
        recent = max(midnight, _quarter(now - TELEMETRY_WINDOW))
        since = state.covered_to or poll_window(*self.location, today).start or midnight
        start = max(midnight, _quarter(since - TELEMETRY_OVERLAP))
        windows = []
        while start < recent:
            end = min(start + TELEMETRY_WINDOW, recent)
            windows.append((start, end))
            start = end
        return [*windows, (recent, now)]

    async def _poll(self, state: SiteState, now: datetime, today: date) -> None:
        client = self.client
        site = self.site_id
        opts = self.options
        midnight = self.local_midnight(today)

        if not state.site or not state.site_fetched or now - state.site_fetched > SITE_REFRESH:
            state.site = await client.site(site)
            devices = await client.devices(site)
            state.devices = devices if isinstance(devices, list) else []
            state.site_fetched = now

        windows = self._telemetry_windows(state, now, today)
        for start, end in windows:
            body = await client.inverter_telemetry(site, start, end)
            telemetry = parse_telemetry(body, "inverters")
            merge_quarters(state.quarters, telemetry)
            state.covered_to = end
        previous = state.today if state.today and state.today.day == today else None
        state.today = summarize_inverters(telemetry, today, state.quarters, previous)

        if opts.overview:
            body = await client.overview(site)
            state.overview = body if isinstance(body, dict) else None
        if opts.storage:
            body = await client.storage_telemetry(site, windows[-1][0], now)
            state.storage = body if isinstance(body, dict) else None

        if opts.inverter_status == STATUS_POLL or (
            opts.inverter_status == STATUS_HOURLY
            and (not state.status_fetched or now - state.status_fetched >= STATUS_EVERY)
        ):
            body = await client.inverter_status(site, max(midnight, now - STATUS_WINDOW), now)
            state.status = merge_status(state.status, body)
            state.status_fetched = now

        if opts.totals:
            totals = state.totals
            if totals.needs_baseline(today):
                jan1 = self.local_midnight(date(today.year, 1, 1))
                if midnight <= jan1:
                    totals.set_empty_baseline(today)
                else:
                    body = await client.energy(site, "MONTH", jan1, midnight)
                    totals.set_from_month_series(Series.from_api(body), today)
            if totals.needs_prior_years(today):
                await self._fetch_prior_years(state, today)

        if opts.alerts and state.alerts_fetched != today:
            body = await client.open_alerts(site)
            state.alerts_open = len(body) if isinstance(body, list) else 0
            state.alerts_fetched = today

    async def _fetch_prior_years(self, state: SiteState, today: date) -> None:
        jan1 = self.local_midnight(date(today.year, 1, 1))
        meta = self.metadata
        installed = meta.installation_date if meta else None
        if installed is None or installed >= jan1:
            state.totals.set_prior_years(0.0, today)
            return
        total = 0.0
        # resolution=YEAR is the only one without a window limit.
        body = await self.client.energy(self.site_id, "YEAR", installed, jan1)
        series = Series.from_api(body)
        for sample in series.samples:
            if sample.value is not None and sample.timestamp and sample.timestamp.year < today.year:
                total += sample.value
        state.totals.set_prior_years(total, today)

    # ------------------------------------------------------------------ export

    async def async_export_energy(
        self, start: date, end: date, days_per_call: int
    ) -> dict[str, Any]:
        """Daily energy for the site days ``start``..``end``, kept in ONE file in /config.

        The file is read first and only the days it does not hold yet are requested, one call
        per block of ``days_per_call`` days (one credit each, counted in the ledger). It is
        rewritten after every block, so a timeout or a failure never loses what was fetched
        and repeating the action costs nothing for days that are already there. Today is a
        partial day and is never stored.
        """
        today = self.today()
        if start > end or end > today or (end - start).days >= EXPORT_MAX_DAYS:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="export_range")
        last_day = min(end, today - timedelta(days=1))
        path = self.hass.config.path(EXPORT_FILE)
        errors: list[dict[str, str]] = []
        calls = fetched = 0
        async with self._export_lock:
            stored = await self.hass.async_add_executor_job(_read_export, path)
            if stored and str(stored.get("site_id")) != str(self.site_id):
                raise ServiceValidationError(
                    translation_domain=DOMAIN,
                    translation_key="export_site",
                    translation_placeholders={"file": EXPORT_FILE},
                )
            days: dict[date, float | None] = {
                date.fromisoformat(row["date"]): row["wh"] for row in stored.get("values", [])
            }
            wanted = [start + timedelta(n) for n in range((last_day - start).days + 1)]
            windows = _blocks([d for d in wanted if d not in days], days_per_call)
            if windows and (self.ledger.exhausted or len(windows) > self.credits_remaining):
                raise ServiceValidationError(
                    translation_domain=DOMAIN,
                    translation_key="export_credits",
                    translation_placeholders={
                        "calls": str(len(windows)),
                        "remaining": str(self.credits_remaining),
                    },
                )
            for first, last in windows:
                frm = self.local_midnight(first)
                to = min(self.local_midnight(last + timedelta(days=1)), dt_util.utcnow())
                try:
                    calls += 1
                    body = await self._energy_with_retry(frm, to)
                except SolarEdgeError as err:
                    errors.append(
                        {"from": first.isoformat(), "to": last.isoformat(), "error": str(err)}
                    )
                    if isinstance(err, SolarEdgeAuthenticationError):
                        self.config_entry.async_start_reauth(self.hass)
                    elif isinstance(err, SolarEdgeCreditLimitError):
                        self.ledger.exhausted = True
                        self.ledger.used = max(self.ledger.used, self.credit_limit)
                    await self.async_save()
                    break
                series = Series.from_api(body)
                unit = series.unit or "WH"  # the request asks for Wh
                got: dict[date, float | None] = {}
                for sample in series.samples:
                    if sample.timestamp is None:
                        continue
                    sample_day = sample.timestamp.astimezone(self.site_tz).date()
                    if first <= sample_day <= last:
                        got.setdefault(sample_day, to_watt_hours(sample.value, unit))
                # A day the API has no value for is stored as null so it is not asked again.
                for n in range((last - first).days + 1):
                    day = first + timedelta(n)
                    days[day] = got.get(day)
                fetched += (last - first).days + 1
                await self.hass.async_add_executor_job(
                    _write_export,
                    path,
                    {
                        "site_id": str(self.site_id),
                        "resolution": "DAY",
                        "unit": "Wh",
                        "values": [{"date": d.isoformat(), "wh": days[d]} for d in sorted(days)],
                    },
                )
                await self.async_save()
            if calls and not self.ledger.exhausted:
                await self.async_sync_credits()
        if errors and not fetched:
            raise HomeAssistantError(errors[0]["error"])
        have = [d for d in wanted if d in days]
        return {
            "site_id": self.site_id,
            "file": path,
            "resolution": "DAY",
            "unit": "Wh",
            "start": start.isoformat(),
            "end": last_day.isoformat(),
            "calls": calls,
            "days_fetched": fetched,
            "days_missing": len(wanted) - len(have),
            "credits_used": self.ledger.used,
            "credits_remaining": self.credits_remaining,
            "total_wh": sum(days[d] or 0.0 for d in have),
            "values": [{"date": d.isoformat(), "wh": days[d]} for d in have],
            "errors": errors,
        }

    async def _energy_with_retry(self, frm: datetime, to: datetime) -> Any:
        """GET /energy; waits out the per-minute window instead of failing the whole export."""
        retries = 0
        while True:
            try:
                return await self.client.energy(self.site_id, "DAY", frm, to)
            except SolarEdgeRateLimitError as err:
                retries += 1
                if retries > EXPORT_RATE_LIMIT_RETRIES:
                    raise
                await asyncio.sleep(err.retry_after or EXPORT_RATE_LIMIT_WAIT)

    # ------------------------------------------------------------------ issues

    def _issue(self, key: str) -> str:
        return f"{key}_{self.config_entry.entry_id}"

    @property
    def consent_expires(self) -> datetime | None:
        """When the 24-month Site Access grant runs out."""
        granted = dt_util.parse_datetime(self.config_entry.data.get(CONF_GRANTED_AT) or "")
        return add_months(granted, GRANT_MONTHS) if granted else None

    def _check_billing_day(self) -> None:
        """Entries created before the setup asked for it only have a guessed day."""
        if self.balance or self.config_entry.options.get(CONF_BILLING_CONFIRMED):
            ir.async_delete_issue(self.hass, DOMAIN, self._issue(ISSUE_BILLING_DAY))
            return
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            self._issue(ISSUE_BILLING_DAY),
            is_fixable=True,
            severity=ir.IssueSeverity.WARNING,
            translation_key=ISSUE_BILLING_DAY,
            translation_placeholders={"day": str(self.options.billing_day)},
            data={"entry_id": self.config_entry.entry_id},
        )

    def _check_consent(self) -> None:
        expires = self.consent_expires
        if expires and expires - dt_util.utcnow() < CONSENT_WARNING:
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                self._issue(ISSUE_CONSENT),
                is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key=ISSUE_CONSENT,
                translation_placeholders={
                    "date": expires.astimezone(self.site_tz).strftime("%d.%m.%Y")
                },
            )
        else:
            ir.async_delete_issue(self.hass, DOMAIN, self._issue(ISSUE_CONSENT))


def options_preview(
    coordinator: SolarEdgeCoordinator, options: dict[str, Any]
) -> dict[str, str]:
    """Numbers shown in the options flow before saving."""
    opts = Options.from_mapping(options, coordinator.options.billing_day)
    fixed = coordinator.compute_interval(replace(opts, mode=MODE_FIXED))
    adaptive = coordinator.compute_interval(replace(opts, mode=MODE_ADAPTIVE))
    projected = coordinator.projected_use(opts)
    return {
        "fixed": f"{fixed:.0f}" if fixed else "-",
        "adaptive": f"{adaptive:.0f}" if adaptive else "-",
        "calls_per_poll": str(opts.calls_per_poll),
        "daily_fixed": f"{coordinator.daily_calls(opts):.1f}",
        "used": str(coordinator.ledger.used),
        "limit": str(coordinator._limit(opts)),
        "projected": str(projected) if projected is not None else "-",
    }


type SolarEdgeConfigEntry = ConfigEntry[SolarEdgeCoordinator]
