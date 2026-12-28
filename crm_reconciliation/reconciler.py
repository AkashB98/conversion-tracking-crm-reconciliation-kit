"""Reconcile platform conversion reports against CRM closed outcomes.

Fixed attribution order -- every dollar of the gap gets exactly ONE cause,
checked in this order so overlaps can never double-count:

1. duplicate_platform_event -- extra copies of a platform event_id. (Kept
   deliberately small: full event-stream dedupe is the sibling kit
   ads-measurement-integration-kit's job; here a duplicate is just the
   first explanation checked for a repeated platform row.)
2. outside_window -- click-to-order gap exceeds the 7-day window: the
   platform counts it, the CRM's attribution does not.
3. click_vs_order_date -- inside the window, but the platform books on the
   click date and the CRM on the order date. Signed: a shift that crosses
   the period boundary moves dollars into (+ ) or out of (-) the period.
4. timezone_day_shift -- click and order share a UTC date, but the CRM's
   local day differs from the platform's UTC day. Moves dollars between
   days; nets to zero overall.
5. missing_offline_upload -- a CRM order with no platform event at all:
   a conversion the platform never saw. Negative: it makes the CRM total
   HIGHER than the platform's for those dollars.

Anything left over is the unexplained residual, reported plainly. The
reconciler has no rule for value disagreements between the two systems
on the same click, so those dollars land in the residual by design --
inventing a rule to make the residual zero would be lying.
"""
from __future__ import annotations

from dataclasses import dataclass

from .models import (WINDOW_DAYS, Dataset, crm_day, order_day_utc,
                     platform_day, click_day_utc)

DUPLICATE = "duplicate_platform_event"
OUTSIDE_WINDOW = "outside_window"
CLICK_VS_ORDER = "click_vs_order_date"
TIMEZONE_SHIFT = "timezone_day_shift"
MISSING_UPLOAD = "missing_offline_upload"

CAUSE_ORDER = (DUPLICATE, OUTSIDE_WINDOW, CLICK_VS_ORDER, TIMEZONE_SHIFT,
               MISSING_UPLOAD)


@dataclass(frozen=True)
class Cause:
    code: str
    signed_cents: int  # contribution to (platform_total - crm_total)
    count: int
    gross_cents: int  # total dollars touched, regardless of sign


@dataclass(frozen=True)
class Reconciliation:
    platform_total_cents: int
    crm_total_cents: int
    causes: tuple[Cause, ...]
    unexplained_residual_cents: int
    timezone_all_days_net_cents: int
    timezone_daily_shifts: tuple[tuple[str, int], ...]  # (day, signed cents)

    @property
    def gap_cents(self) -> int:
        return self.platform_total_cents - self.crm_total_cents

    @property
    def explained_cents(self) -> int:
        return sum(c.signed_cents for c in self.causes)

    def cause(self, code: str) -> Cause:
        return next(c for c in self.causes if c.code == code)


def _is_outside_window(click_ts: str, order_ts: str) -> bool:
    return (order_day_utc(order_ts) - click_day_utc(click_ts)).days > WINDOW_DAYS


def reconcile(ds: Dataset) -> Reconciliation:
    orders_by_click = {o.click_id: o for o in ds.crm_orders
                       if o.click_id is not None}

    platform_total = sum(e.value_cents for e in ds.platform_events
                         if ds.in_period(platform_day(e.click_ts_utc)))

    # CRM attributed total: orders booked (local day) in the period whose
    # click-to-order gap is inside the window. Offline orders (no click)
    # always count -- they are the CRM's own closed outcomes.
    first_event_by_click: dict[str, object] = {}
    for e in ds.platform_events:
        first_event_by_click.setdefault(e.click_id, e)
    crm_total = 0
    for o in ds.crm_orders:
        if not ds.in_period(crm_day(o.order_ts_utc)):
            continue
        ev = first_event_by_click.get(o.click_id) if o.click_id else None
        if ev is not None and _is_outside_window(ev.click_ts_utc,
                                                  o.order_ts_utc):
            continue
        crm_total += o.value_cents

    signed = {code: 0 for code in CAUSE_ORDER}
    counts = {code: 0 for code in CAUSE_ORDER}
    gross = {code: 0 for code in CAUSE_ORDER}
    consumed_clicks: set[str] = set()

    # 1. duplicate_platform_event --------------------------------------
    seen_ids: set[str] = set()
    deduped = []
    for e in ds.platform_events:
        if e.event_id in seen_ids:
            if ds.in_period(platform_day(e.click_ts_utc)):
                signed[DUPLICATE] += e.value_cents
                counts[DUPLICATE] += 1
                gross[DUPLICATE] += e.value_cents
            continue
        seen_ids.add(e.event_id)
        deduped.append(e)

    # 2. outside_window --------------------------------------------------
    for e in deduped:
        order = orders_by_click.get(e.click_id)
        if order is None:
            continue
        if _is_outside_window(e.click_ts_utc, order.order_ts_utc):
            consumed_clicks.add(e.click_id)
            if ds.in_period(platform_day(e.click_ts_utc)):
                signed[OUTSIDE_WINDOW] += e.value_cents
                counts[OUTSIDE_WINDOW] += 1
                gross[OUTSIDE_WINDOW] += e.value_cents

    # 3 & 4. day-shift causes (click_vs_order first, then timezone) -----
    tz_daily: dict[str, int] = {}
    tz_all_days_net = 0
    for e in deduped:
        if e.click_id in consumed_clicks:
            continue
        order = orders_by_click.get(e.click_id)
        if order is None:
            continue
        p_day = platform_day(e.click_ts_utc)
        c_day = crm_day(order.order_ts_utc)
        if click_day_utc(e.click_ts_utc) != order_day_utc(order.order_ts_utc):
            code = CLICK_VS_ORDER
        elif p_day != c_day:
            code = TIMEZONE_SHIFT
        else:
            continue  # same day by every definition: no shift to explain
        consumed_clicks.add(e.click_id)
        counts[code] += 1
        gross[code] += e.value_cents
        # Signed period impact: platform dollars in-period minus CRM
        # dollars in-period for this conversion. Internal shifts net 0.
        net = 0
        if ds.in_period(p_day):
            net += e.value_cents
        if ds.in_period(c_day):
            net -= order.value_cents
        signed[code] += net
        if code == TIMEZONE_SHIFT:
            tz_all_days_net += e.value_cents - order.value_cents
            tz_daily[p_day.isoformat()] = (tz_daily.get(p_day.isoformat(), 0)
                                            + e.value_cents)
            tz_daily[c_day.isoformat()] = (tz_daily.get(c_day.isoformat(), 0)
                                           - order.value_cents)

    # 5. missing_offline_upload ------------------------------------------
    deduped_clicks = {e.click_id for e in deduped}
    for o in ds.crm_orders:
        if o.click_id is not None and o.click_id in consumed_clicks:
            continue
        has_platform_event = (o.click_id is not None
                              and o.click_id in deduped_clicks)
        if has_platform_event:
            continue
        if ds.in_period(crm_day(o.order_ts_utc)):
            signed[MISSING_UPLOAD] -= o.value_cents
            counts[MISSING_UPLOAD] += 1
            gross[MISSING_UPLOAD] += o.value_cents

    causes = tuple(Cause(code=code, signed_cents=signed[code],
                         count=counts[code], gross_cents=gross[code])
                   for code in CAUSE_ORDER)
    explained = sum(signed.values())
    gap = platform_total - crm_total
    return Reconciliation(
        platform_total_cents=platform_total,
        crm_total_cents=crm_total,
        causes=causes,
        unexplained_residual_cents=gap - explained,
        timezone_all_days_net_cents=tz_all_days_net,
        timezone_daily_shifts=tuple(sorted(tz_daily.items())),
    )
