# Conversion Tracking CRM Reconciliation Kit

**The platform says $2,020.00. The CRM says $1,687.00. This kit explains
the $333.00 gap dollar by dollar, by named cause — and says plainly that
$68.00 of it cannot be explained.**

An ad platform and a CRM rarely disagree because one of them is broken.
They disagree because they *define a conversion differently*: the platform
books on the click date in UTC and counts everything its click saw; the
CRM books on the order date in local time and only counts orders inside
its 7-day attribution window. This kit rebuilds that reconciliation as
deterministic, stdlib-only Python over a synthetic dataset for a fictional
advertiser (**Northwind Nook**, home goods): a generator that plants each
discrepancy cause on purpose, a reconciler that attributes every dollar of
the gap to exactly one cause in a fixed order, and an unexplained residual
that is reported honestly instead of being absorbed by an invented rule.

> **Synthetic data only.** Every campaign, click, and order is fabricated
> by the generator in this repo. No real analytics, customer, or revenue
> data is used anywhere.

All money is integer cents. No network, no API keys, no dependencies
beyond Python 3.10+ standard library.

## The headline (seeded dataset, period 2026-01-12 .. 2026-01-20)

| Line | Signed impact |
|---|---|
| Platform total | $2,020.00 |
| CRM total | $1,687.00 |
| **Gap (platform − CRM)** | **+$333.00** |
| duplicate_platform_event | +$260.00 |
| outside_window | +$205.00 |
| click_vs_order_date | +$55.00 |
| timezone_day_shift | $0.00 (gross $115.00 moved between days) |
| missing_offline_upload | −$255.00 |
| **Explained total** | **+$265.00** |
| **Unexplained residual** | **+$68.00** |

Causes are **signed, never just the net**: the −$255.00 of CRM orders the
platform never saw partially cancels the +$520.00 of platform-side causes
in the net gap, and the table shows both instead of hiding the offset.

## The causes, in fixed attribution order

Every dollar gets exactly **one** cause, checked in this order — that is
what stops a conversion that is both duplicated *and* outside the window
from being counted twice (in the dataset, one is: its extra copy lands in
cause 1, its first copy in cause 2, never both).

1. **duplicate_platform_event** — a retried platform export repeats an
   `event_id`; extra copies are platform dollars with no CRM counterpart.
   *(Deliberately small — see the differentiation note below.)*
2. **outside_window** — click-to-order gap exceeds 7 days. The platform
   counts it; the CRM's attribution window rejects it. Exactly 7 days is
   inside (a boundary case is planted and passes).
3. **click_vs_order_date** — inside the window, but the platform books on
   the click date and the CRM on the order date. Signed: a conversion
   clicked in-period but ordered after period-end is +$140.00; one clicked
   before the period but ordered in-period is −$85.00; shifts inside the
   period net to zero and only show up in the gross ($455.00 touched).
4. **timezone_day_shift** — click and order share a UTC date, but the
   CRM's local day (America/Chicago) is the day before. Dollars move
   between days (+$70.00 onto Jan 14 / −$70.00 off Jan 13, +$45.00 onto
   Jan 16 / −$45.00 off Jan 15) and **net to exactly $0.00 overall** —
   the evals assert this, because a timezone cause that doesn't net to
   ~zero is a bug, not a timezone effect.
5. **missing_offline_upload** — CRM orders with no platform event at all
   (offline sales never uploaded). Negative: for these dollars the CRM is
   *higher* than the platform.

**The sixth cause is unknown — on purpose.** The generator plants two
conversions whose platform value is higher than the CRM value for the
same click (+$48.00 and +$20.00). The reconciler has no rule for value
disagreements, so those $68.00 land in the **unexplained residual**,
stated plainly in the headline output. A reconciliation that always
explains 100% is one that invented a rule; this one would rather report
the hole.

## How this differs from ads-measurement-integration-kit

That kit works *inside one system*: it merges a browser pixel stream and
a server conversion-API stream that describe the **same** conversions
into one true count, deduping event streams (its full treatment of
duplicate deliveries lives there — this kit keeps its duplicate rule to
one small first check and links back rather than repeating it).

This kit works *between two systems that define a conversion
differently*. There is no shared event stream to dedupe: there are two
books, kept under different rules — CRM vs platform, a 7-day attribution
window vs count-everything, order-date vs click-date booking, local vs
UTC days — and the deliverable is not a merged count but an explanation:
which definitional difference accounts for which dollars, and which
dollars no known difference accounts for.

## Quick start

```bash
python3 run_demo.py                       # headline reconciliation table
python3 cli.py report                       # same table
python3 cli.py check                        # CI gate (see below)
python3 cli.py check --max-residual-cents 10000   # tolerate up to $100 unexplained
python3 evals/run_evals.py                # golden evals: 10 passed, 0 failed
python3 -m pytest tests -q                # 22 tests
```

**`check` behaviour:** exit `0` when the absolute unexplained residual is
within `--max-residual-cents` (default 0), exit `1` when it exceeds it —
an unexplained gap is a finding, not a pass — and exit `2` on usage/IO
errors. On the seeded dataset `check` exits 1 by design: the planted
unknown cause leaves a real +$68.00 residual, and the gate refuses to
call that clean.

## Layout

- `crm_reconciliation/models.py` — frozen dataclasses; platform day =
  UTC click date, CRM day = local (America/Chicago) order date; all money
  integer cents.
- `crm_reconciliation/generator.py` — the deterministic Northwind Nook
  dataset: clean conversions, a 7-day boundary case, and every planted
  cause, including the one the tool cannot know about.
- `crm_reconciliation/reconciler.py` — totals under each system's own
  definition, then the five causes in fixed order, then the residual.
- `cli.py` — `demo` / `report` / `check` (exit 0/1/2 as documented above).
- `evals/run_evals.py` — 10 golden evals, writing the byte-stable
  `evals/eval_report.json` (md5 `1321d73b2a2f9a104c061507ba64ce32`,
  identical across 3 verified runs).
- `tests/` — 22 pytest tests: every cause, the window boundary (7 days
  in, 8 days out), the fixed-order overlap case, timezone netting,
  signed-vs-net reporting, CLI exit codes, and a no-network check.

## Honest scope

Synthetic data only — no real platform exports, CRM records, or personal
data. The dataset is kind in the ways seeded datasets are: every platform
event has at most one matching CRM order, click ids are never reused
across conversions, and the unknown cause is a clean value delta. Real
reconciliations face click-id collisions, partial uploads, and currency
rounding, and their residuals are uglier — which is the point of
reporting the residual instead of engineering it to zero. The window
(7 days), timezone (America/Chicago), and period are explicit constants,
easy to change per advertiser.
