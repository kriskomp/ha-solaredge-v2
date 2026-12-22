"""Constants for the SolarEdge Monitoring API v2 integration."""

from __future__ import annotations

from datetime import timedelta
import logging
from typing import Final

DOMAIN: Final = "solaredge_v2"
LOGGER = logging.getLogger(__package__)
MANUFACTURER: Final = "SolarEdge"

STORAGE_VERSION: Final = 1

# Entry data
CONF_SITE_ID: Final = "site_id"
CONF_REDIRECT_URI: Final = "redirect_uri"
CONF_TOKEN: Final = "token"
CONF_GRANTED_AT: Final = "granted_at"
CONF_INITIAL: Final = "initial"  # site body + calls spent by the setup flow
CONF_MIGRATE_FROM: Final = "migrate_from"  # built-in solaredge entry to take over
CORE_DOMAIN: Final = "solaredge"
CALLBACK_PATH: Final = "/api/solaredge_v2/callback"

# Options
CONF_POLL_MODE: Final = "poll_mode"
CONF_MONTHLY_CREDITS: Final = "monthly_credits"
CONF_BILLING_DAY: Final = "billing_day"
CONF_RESERVE_PERCENT: Final = "reserve_percent"
CONF_MIN_INTERVAL: Final = "min_interval"
CONF_TOTALS: Final = "totals"
CONF_ALERTS: Final = "alerts"
CONF_OVERVIEW: Final = "overview"
CONF_STORAGE: Final = "storage"
CONF_INVERTER_STATUS: Final = "inverter_status"
CONF_LIFETIME_COUNTER: Final = "lifetime_counter"
STATUS_OFF: Final = "off"
STATUS_HOURLY: Final = "hourly"
STATUS_POLL: Final = "poll"
CONF_BILLING_CONFIRMED: Final = "billing_day_confirmed"

DEFAULT_MONTHLY_CREDITS: Final = 2000
DEFAULT_RESERVE_PERCENT: Final = 10
DEFAULT_MIN_INTERVAL: Final = 10
MIN_INTERVAL_FLOOR: Final = 5

GRANT_MONTHS: Final = 24
CONSENT_WARNING: Final = timedelta(days=30)
TOKEN_KEEPALIVE: Final = timedelta(days=20)  # refresh tokens die after 30 days unused
SITE_REFRESH: Final = timedelta(days=7)
POWER_STALE: Final = timedelta(minutes=60)

ISSUE_CREDITS: Final = "credits_exhausted"
ISSUE_DEPLETION: Final = "credits_depletion"
ISSUE_CONSENT: Final = "consent_expiring"
ISSUE_MIGRATED: Final = "core_migrated"
ISSUE_BILLING_DAY: Final = "billing_day_unconfirmed"

SERVICE_SET_CREDITS: Final = "set_credits_used"
SERVICE_REFRESH: Final = "refresh"
SERVICE_EXPORT_ENERGY: Final = "export_energy"
ATTR_CONFIG_ENTRY_ID: Final = "config_entry_id"
ATTR_USED: Final = "used"
ATTR_START_DATE: Final = "start_date"
ATTR_END_DATE: Final = "end_date"
ATTR_DAYS_PER_CALL: Final = "days_per_call"

EXPORT_DEFAULT_DAYS_PER_CALL: Final = 31
EXPORT_MAX_DAYS_PER_CALL: Final = 31  # the API: DAY resolution takes at most 1 month
EXPORT_FILE: Final = "solaredge_v2_export.json"  # in /config
EXPORT_MAX_DAYS: Final = 3660
EXPORT_RATE_LIMIT_RETRIES: Final = 3
EXPORT_RATE_LIMIT_WAIT: Final = 60  # seconds, when the API sends no retry-after
