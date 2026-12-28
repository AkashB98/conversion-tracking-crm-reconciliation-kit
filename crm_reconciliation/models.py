"""Data models. All money is integer cents; timestamps are UTC ISO strings.

Two systems that define a conversion differently:

* the ad platform books a conversion on its CLICK date, in UTC, and counts
  any conversion whose click it saw -- including ones the CRM later rejects;
* the CRM books a closed order on its ORDER date, in the business's local
  timezone (America/Chicago here), and only counts orders attributed inside
  the 7-day click-to-order window.

Neither total is "wrong"; they disagree for named, measurable reasons.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

LOCAL_TZ = ZoneInfo("America/Chicago")
WINDOW_DAYS = 7


def parse_ts(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(timezone.utc)


def platform_day(click_ts_utc: str) -> date:
    """The day the platform books the conversion: UTC date of the click."""
    return parse_ts(click_ts_utc).date()


def crm_day(order_ts_utc: str) -> date:
    """The day the CRM books the order: local date of the order."""
    return parse_ts(order_ts_utc).astimezone(LOCAL_TZ).date()


def order_day_utc(order_ts_utc: str) -> date:
    return parse_ts(order_ts_utc).date()


def click_day_utc(click_ts_utc: str) -> date:
    return parse_ts(click_ts_utc).date()


@dataclass(frozen=True)
class PlatformEvent:
    event_id: str  # duplicates share this id (a retried platform export)
    click_id: str
    campaign_id: str
    click_ts_utc: str
    reported_ts_utc: str  # when the platform reported it (same day here)
    value_cents: int


@dataclass(frozen=True)
class CrmOrder:
    order_id: str
    click_id: str | None  # None = no click was ever recorded for it
    campaign_id: str
    order_ts_utc: str
    value_cents: int


@dataclass(frozen=True)
class Dataset:
    platform_events: tuple[PlatformEvent, ...]
    crm_orders: tuple[CrmOrder, ...]
    period_start: date
    period_end: date  # inclusive
    # Ground truth for the eval harness only -- the reconciler never reads
    # these. unknown_value_delta_cents is the total planted value gap of the
    # one cause the tool does not know about.
    unknown_value_delta_cents: int = 0
    notes: dict = field(default_factory=dict)

    def in_period(self, day: date) -> bool:
        return self.period_start <= day <= self.period_end
