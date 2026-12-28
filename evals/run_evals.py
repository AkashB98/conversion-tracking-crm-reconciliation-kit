#!/usr/bin/env python3
"""Golden evals for the conversion reconciliation kit.

Writes evals/eval_report.json. Byte-stable: fixed case order, sorted keys,
no timestamps. Exits non-zero if any case fails.
"""
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cli
from crm_reconciliation.generator import build_dataset, dataset_bytes
from crm_reconciliation.reconciler import (
    CLICK_VS_ORDER, DUPLICATE, MISSING_UPLOAD, OUTSIDE_WINDOW,
    TIMEZONE_SHIFT, reconcile)

DATASET_MD5 = "4b97be7dc2a2ce14c0808a0ee55f5b70"


def run_cases():
    ds = build_dataset()
    rec = reconcile(ds)
    cases = []

    def case(cid, ok, detail):
        cases.append({"id": cid, "passed": bool(ok), "detail": detail})

    case("E1_generator_determinism",
         hashlib.md5(dataset_bytes(ds)).hexdigest() == DATASET_MD5,
         f"dataset md5 pinned at {DATASET_MD5}")
    case("E2_headline_totals",
         (rec.platform_total_cents, rec.crm_total_cents, rec.gap_cents)
         == (202000, 168700, 33300),
         "platform 202000, CRM 168700, gap +33300 cents")
    case("E3_per_cause_signed",
         {c.code: c.signed_cents for c in rec.causes} == {
             DUPLICATE: 26000, OUTSIDE_WINDOW: 20500, CLICK_VS_ORDER: 5500,
             TIMEZONE_SHIFT: 0, MISSING_UPLOAD: -25500},
         "dup +26000, outside +20500, click-vs-order +5500, "
         "timezone 0, missing -25500")
    case("E4_gap_fully_accounted",
         rec.explained_cents + rec.unexplained_residual_cents == rec.gap_cents
         and rec.explained_cents == 26500,
         "explained 26500 + residual = gap 33300")
    case("E5_residual_is_the_unknown_cause",
         rec.unexplained_residual_cents == ds.unknown_value_delta_cents == 6800,
         "residual +6800 == planted unknown value delta; no rule catches it")
    case("E6_timezone_nets_to_zero",
         rec.timezone_all_days_net_cents == 0
         and rec.cause(TIMEZONE_SHIFT).gross_cents == 11500
         and sum(v for _, v in rec.timezone_daily_shifts) == 0,
         "timezone gross 11500 moved between days, net 0 overall")
    case("E7_fixed_order_no_double_count",
         rec.cause(DUPLICATE).count == 3
         and rec.cause(OUTSIDE_WINDOW).count == 2,
         "duplicated outside-window event: extra copy = duplicate, "
         "first copy = outside_window, never both")
    case("E8_signed_not_net_only",
         rec.cause(MISSING_UPLOAD).signed_cents == -25500
         and rec.gap_cents == 33300,
         "negative missing-upload cause reported signed; it partially "
         "cancels the positive causes in the net")
    case("E9_cli_check_gate",
         cli.main(["check"]) == 1
         and cli.main(["check", "--max-residual-cents", "6800"]) == 0
         and cli.main(["demo"]) == 0,
         "check exits 1 at default threshold, 0 at residual tolerance, "
         "demo exits 0")
    case("E10_integer_cents_everywhere",
         all(type(v) is int for v in
             [rec.platform_total_cents, rec.crm_total_cents,
              rec.unexplained_residual_cents]
             + [c.signed_cents for c in rec.causes]),
         "all money is int cents, no floats")
    return cases


def main() -> int:
    cases = run_cases()
    passed = sum(1 for c in cases if c["passed"])
    report = {
        "evals_passed": passed,
        "evals_failed": len(cases) - passed,
        "evals_total": len(cases),
        "cases": cases,
    }
    out = Path(__file__).resolve().parent / "eval_report.json"
    out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n",
                   encoding="utf-8")
    for c in cases:
        print(f"{'PASS' if c['passed'] else 'FAIL'} {c['id']} -- {c['detail']}")
    print(f"EVALS: {passed} passed, {len(cases) - passed} failed, "
          f"{len(cases)} total")
    return 0 if passed == len(cases) else 1


if __name__ == "__main__":
    sys.exit(main())
