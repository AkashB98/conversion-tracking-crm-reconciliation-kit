"""Tests for every cause, the fixed attribution order, and the residual."""
from datetime import date

from crm_reconciliation.generator import build_dataset
from crm_reconciliation.models import CrmOrder, Dataset, PlatformEvent
from crm_reconciliation.reconciler import (
    CLICK_VS_ORDER, DUPLICATE, MISSING_UPLOAD, OUTSIDE_WINDOW,
    TIMEZONE_SHIFT, reconcile)

PERIOD = (date(2026, 1, 12), date(2026, 1, 20))


def make_ds(events, orders):
    return Dataset(platform_events=tuple(events), crm_orders=tuple(orders),
                   period_start=PERIOD[0], period_end=PERIOD[1])


def ev(eid, click, ts, value):
    return PlatformEvent(event_id=eid, click_id=click, campaign_id="c",
                         click_ts_utc=ts, reported_ts_utc=ts,
                         value_cents=value)


def order(oid, click, ts, value):
    return CrmOrder(order_id=oid, click_id=click, campaign_id="c",
                    order_ts_utc=ts, value_cents=value)


def test_headline_totals_pinned():
    rec = reconcile(build_dataset())
    assert rec.platform_total_cents == 202000
    assert rec.crm_total_cents == 168700
    assert rec.gap_cents == 33300


def test_per_cause_signed_pinned():
    rec = reconcile(build_dataset())
    assert rec.cause(DUPLICATE).signed_cents == 26000
    assert rec.cause(OUTSIDE_WINDOW).signed_cents == 20500
    assert rec.cause(CLICK_VS_ORDER).signed_cents == 5500
    assert rec.cause(TIMEZONE_SHIFT).signed_cents == 0
    assert rec.cause(MISSING_UPLOAD).signed_cents == -25500
    assert rec.explained_cents == 26500


def test_explained_plus_residual_equals_gap():
    rec = reconcile(build_dataset())
    assert rec.explained_cents + rec.unexplained_residual_cents == rec.gap_cents


def test_residual_is_exactly_the_unknown_planted_delta():
    ds = build_dataset()
    rec = reconcile(ds)
    assert rec.unexplained_residual_cents == 6800
    assert rec.unexplained_residual_cents == ds.unknown_value_delta_cents != 0


def test_signed_gaps_reported_not_just_net():
    # Missing uploads are negative and partially cancel the positive
    # causes in the net; the table must still show each cause signed.
    rec = reconcile(build_dataset())
    assert rec.cause(MISSING_UPLOAD).signed_cents < 0
    assert rec.cause(DUPLICATE).signed_cents > 0
    assert rec.gap_cents < (rec.cause(DUPLICATE).signed_cents
                             + rec.cause(OUTSIDE_WINDOW).signed_cents)


def test_fixed_order_duplicate_of_outside_event_counts_once_as_duplicate():
    # One conversion that is BOTH duplicated and outside the window: the
    # extra copy is a duplicate (rule 1), the first copy is outside_window
    # (rule 2); no dollar is counted twice.
    ds = make_ds(
        [ev("e1", "k1", "2026-01-12T14:00:00Z", 11000),
         ev("e1", "k1", "2026-01-12T14:00:00Z", 11000)],
        [order("o1", "k1", "2026-01-20T14:00:00Z", 11000)])
    rec = reconcile(ds)
    assert rec.cause(DUPLICATE).signed_cents == 11000
    assert rec.cause(DUPLICATE).count == 1
    assert rec.cause(OUTSIDE_WINDOW).signed_cents == 11000
    assert rec.cause(OUTSIDE_WINDOW).count == 1
    assert rec.unexplained_residual_cents == 0


def test_window_boundary_seven_days_inside_eight_days_outside():
    inside = make_ds(
        [ev("e1", "k1", "2026-01-12T15:00:00Z", 10000)],
        [order("o1", "k1", "2026-01-19T15:00:00Z", 10000)])
    rec = reconcile(inside)
    assert rec.cause(OUTSIDE_WINDOW).count == 0
    assert rec.crm_total_cents == 10000
    outside = make_ds(
        [ev("e1", "k1", "2026-01-12T15:00:00Z", 10000)],
        [order("o1", "k1", "2026-01-20T15:00:00Z", 10000)])
    rec = reconcile(outside)
    assert rec.cause(OUTSIDE_WINDOW).signed_cents == 10000
    assert rec.crm_total_cents == 0  # CRM attribution rejects it


def test_timezone_nets_to_zero_with_nonzero_gross():
    rec = reconcile(build_dataset())
    tz = rec.cause(TIMEZONE_SHIFT)
    assert tz.gross_cents == 11500 and tz.count == 2
    assert tz.signed_cents == 0
    assert rec.timezone_all_days_net_cents == 0
    daily = dict(rec.timezone_daily_shifts)
    assert daily["2026-01-14"] == 7000 and daily["2026-01-13"] == -7000
    assert sum(daily.values()) == 0


def test_timezone_pair_classified_as_timezone_not_click_vs_order():
    # Click and order share a UTC date but the local order date differs:
    # that is a timezone shift, not a click-vs-order shift.
    ds = make_ds(
        [ev("e1", "k1", "2026-01-14T01:30:00Z", 7000)],
        [order("o1", "k1", "2026-01-14T02:00:00Z", 7000)])
    rec = reconcile(ds)
    assert rec.cause(TIMEZONE_SHIFT).count == 1
    assert rec.cause(CLICK_VS_ORDER).count == 0


def test_click_vs_order_boundary_signs():
    # Click in period, order after period end: + ; click before period,
    # order in period: - .
    ds = make_ds(
        [ev("e1", "k1", "2026-01-20T16:00:00Z", 14000),
         ev("e2", "k2", "2026-01-11T16:00:00Z", 8500)],
        [order("o1", "k1", "2026-01-21T16:00:00Z", 14000),
         order("o2", "k2", "2026-01-12T16:00:00Z", 8500)])
    rec = reconcile(ds)
    assert rec.cause(CLICK_VS_ORDER).signed_cents == 14000 - 8500


def test_missing_offline_upload_is_negative():
    ds = make_ds([], [order("o1", None, "2026-01-15T17:00:00Z", 7500)])
    rec = reconcile(ds)
    assert rec.cause(MISSING_UPLOAD).signed_cents == -7500
    assert rec.crm_total_cents == 7500 and rec.platform_total_cents == 0


def test_value_disagreement_lands_in_residual_not_a_cause():
    ds = make_ds(
        [ev("e1", "k1", "2026-01-15T15:00:00Z", 18000)],
        [order("o1", "k1", "2026-01-15T18:00:00Z", 13200)])
    rec = reconcile(ds)
    assert rec.unexplained_residual_cents == 4800
    assert all(c.signed_cents == 0 for c in rec.causes)


def test_all_money_is_integer_cents():
    rec = reconcile(build_dataset())
    values = [rec.platform_total_cents, rec.crm_total_cents,
              rec.unexplained_residual_cents]
    values += [c.signed_cents for c in rec.causes]
    assert all(type(v) is int for v in values)
