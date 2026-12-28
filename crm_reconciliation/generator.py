"""Deterministic synthetic dataset for a fictional advertiser, Northwind
Nook (home goods). No real analytics, customer, or revenue data anywhere.

Reporting period: 2026-01-12 .. 2026-01-20 inclusive.

Planted discrepancy causes (the reconciler must find five of them; the
sixth is planted so the tool honestly CANNOT find it):

1. duplicate_platform_event -- retried platform exports repeat an event_id.
2. outside_window -- click-to-order gap of 8-9 days; the platform counts
   them, the CRM's 7-day attribution window rejects them.
3. click_vs_order_date -- platform books on click date, CRM on order date;
   shifts that cross the period boundary move dollars between periods.
4. timezone_day_shift -- platform day is UTC, CRM day is America/Chicago;
   late-night UTC clicks land on the previous local day. Nets to zero.
5. missing_offline_upload -- CRM orders with no click and no platform
   event (offline sales never uploaded to the platform).
6. UNKNOWN -- two platform events report a HIGHER value than the CRM order
   for the same click. The generator knows why; the reconciler has no rule
   for it, so those dollars must land in the unexplained residual.
"""
from __future__ import annotations

from datetime import date

from .models import CrmOrder, Dataset, PlatformEvent

PERIOD_START = date(2026, 1, 12)
PERIOD_END = date(2026, 1, 20)


def _ev(event_id, click_id, campaign, click_ts, value):
    return PlatformEvent(event_id=event_id, click_id=click_id,
                         campaign_id=campaign, click_ts_utc=click_ts,
                         reported_ts_utc=click_ts, value_cents=value)


def _order(order_id, click_id, campaign, order_ts, value):
    return CrmOrder(order_id=order_id, click_id=click_id,
                    campaign_id=campaign, order_ts_utc=order_ts,
                    value_cents=value)


def build_dataset() -> Dataset:
    events: list[PlatformEvent] = []
    orders: list[CrmOrder] = []

    def pair(cid, campaign, click_ts, order_ts, value, crm_value=None,
             copies=1):
        for i in range(copies):
            events.append(_ev(f"evt-{cid.lower()}", cid, campaign,
                              click_ts, value))
        orders.append(_order(f"ord-{cid.lower()}", cid, campaign,
                             order_ts, value if crm_value is None
                             else crm_value))

    # --- clean conversions: same day, same value, counted by both ------
    pair("C01", "camp-a", "2026-01-13T15:00:00Z", "2026-01-13T18:00:00Z", 10000)
    pair("C02", "camp-a", "2026-01-14T16:00:00Z", "2026-01-14T19:00:00Z", 20000)
    pair("C03", "camp-b", "2026-01-15T14:00:00Z", "2026-01-15T20:00:00Z", 15000)
    pair("C04", "camp-b", "2026-01-16T15:00:00Z", "2026-01-16T17:00:00Z", 8000)
    pair("C05", "camp-c", "2026-01-18T15:00:00Z", "2026-01-18T18:00:00Z", 12000)
    # Exactly 7 days click-to-order: INSIDE the window (boundary case).
    pair("C06", "camp-c", "2026-01-12T15:00:00Z", "2026-01-19T15:00:00Z", 10000)

    # --- cause 1: duplicate platform events (retried exports) ----------
    pair("D01", "camp-a", "2026-01-14T13:00:00Z", "2026-01-14T16:00:00Z",
         9000, copies=2)
    pair("D02", "camp-b", "2026-01-17T13:00:00Z", "2026-01-17T16:00:00Z",
         6000, copies=2)

    # --- cause 2: outside the 7-day window ------------------------------
    # O01 is ALSO duplicated: fixed order means the extra copy is cause 1
    # and only the first copy is cause 2 -- never both.
    pair("O01", "camp-a", "2026-01-12T14:00:00Z", "2026-01-20T14:00:00Z",
         11000, copies=2)
    pair("O02", "camp-b", "2026-01-13T14:00:00Z", "2026-01-22T14:00:00Z", 9500)

    # --- cause 3: click date vs order date ------------------------------
    pair("V01", "camp-a", "2026-01-13T16:00:00Z", "2026-01-15T16:00:00Z", 13000)
    pair("V02", "camp-c", "2026-01-20T16:00:00Z", "2026-01-21T16:00:00Z", 14000)
    pair("V03", "camp-c", "2026-01-11T16:00:00Z", "2026-01-12T16:00:00Z", 8500)

    # --- cause 4: timezone day shift (UTC platform day vs local CRM day)
    # Click and order share a UTC date; the local order date is the day
    # before. Both days sit inside the period, so the period net is zero.
    pair("T01", "camp-b", "2026-01-14T01:30:00Z", "2026-01-14T02:00:00Z", 7000)
    pair("T02", "camp-b", "2026-01-16T03:30:00Z", "2026-01-16T04:00:00Z", 4500)

    # --- cause 5: CRM orders never uploaded to the platform -------------
    orders.append(_order("ord-m01", None, "camp-offline",
                         "2026-01-15T17:00:00Z", 7500))
    orders.append(_order("ord-m02", None, "camp-offline",
                         "2026-01-17T17:00:00Z", 12500))
    orders.append(_order("ord-m03", None, "camp-offline",
                         "2026-01-19T17:00:00Z", 5500))

    # --- cause 6: UNKNOWN -- platform value > CRM value, same click -----
    pair("U01", "camp-a", "2026-01-15T15:00:00Z", "2026-01-15T18:00:00Z",
         18000, crm_value=13200)
    pair("U02", "camp-c", "2026-01-18T15:00:00Z", "2026-01-18T19:00:00Z",
         9000, crm_value=7000)

    return Dataset(
        platform_events=tuple(events),
        crm_orders=tuple(orders),
        period_start=PERIOD_START,
        period_end=PERIOD_END,
        unknown_value_delta_cents=(18000 - 13200) + (9000 - 7000),
        notes={"advertiser": "Northwind Nook (fictional)",
               "local_timezone": "America/Chicago"},
    )


def dataset_bytes(ds: Dataset) -> bytes:
    """Stable serialisation of the raw inputs, for determinism checks."""
    lines = []
    for e in ds.platform_events:
        lines.append(f"E|{e.event_id}|{e.click_id}|{e.campaign_id}|"
                     f"{e.click_ts_utc}|{e.value_cents}")
    for o in ds.crm_orders:
        lines.append(f"O|{o.order_id}|{o.click_id}|{o.campaign_id}|"
                     f"{o.order_ts_utc}|{o.value_cents}")
    lines.append(f"P|{ds.period_start.isoformat()}|{ds.period_end.isoformat()}")
    return ("\n".join(lines) + "\n").encode("utf-8")
