#!/usr/bin/env python3
"""CLI: demo / report / check over the synthetic Northwind Nook dataset.

check is the CI gate:
  exit 0 -- |unexplained residual| within --max-residual-cents (default 0)
  exit 1 -- residual exceeds the threshold (an unexplained gap is a finding)
  exit 2 -- usage / IO error
"""
import argparse
import sys

from crm_reconciliation.generator import build_dataset
from crm_reconciliation.reconciler import reconcile


def dollars(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    cents = abs(cents)
    return f"{sign}${cents // 100:,}.{cents % 100:02d}"


def signed_dollars(cents: int) -> str:
    return ("+" if cents > 0 else "") + dollars(cents)


def render_report(rec, ds) -> str:
    lines = [
        f"Conversion reconciliation -- {ds.notes['advertiser']}",
        f"Period: {ds.period_start.isoformat()} .. {ds.period_end.isoformat()} "
        f"(local tz {ds.notes['local_timezone']})",
        "",
        f"Platform total:  {dollars(rec.platform_total_cents)}",
        f"CRM total:       {dollars(rec.crm_total_cents)}",
        f"Gap (platform - CRM): {signed_dollars(rec.gap_cents)}",
        "",
        "Explained, by cause (fixed attribution order, signed):",
    ]
    for cause in rec.causes:
        lines.append(f"  {cause.code:<26} {signed_dollars(cause.signed_cents):>12} "
                     f" (n={cause.count}, gross {dollars(cause.gross_cents)})")
    lines += [
        f"  {'explained total':<26} {signed_dollars(rec.explained_cents):>12}",
        "",
        f"UNEXPLAINED RESIDUAL: {signed_dollars(rec.unexplained_residual_cents)}",
        "The residual is reported, not explained away: the reconciler has",
        "no rule for whatever caused it, and inventing one would be lying.",
        "",
        f"Timezone check: daily shifts net to "
        f"{signed_dollars(rec.timezone_all_days_net_cents)} across all days "
        f"(must be ~zero).",
    ]
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="cli.py")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("demo")
    sub.add_parser("report")
    check = sub.add_parser("check")
    check.add_argument("--max-residual-cents", type=int, default=0)
    args = parser.parse_args(argv)

    ds = build_dataset()
    rec = reconcile(ds)
    if args.cmd in ("demo", "report"):
        print(render_report(rec, ds))
        return 0
    if args.cmd == "check":
        if abs(rec.unexplained_residual_cents) <= args.max_residual_cents:
            print(f"CHECK PASS: residual {signed_dollars(rec.unexplained_residual_cents)} "
                  f"within {dollars(args.max_residual_cents)}")
            return 0
        print(f"CHECK FAIL: unexplained residual "
              f"{signed_dollars(rec.unexplained_residual_cents)} exceeds "
              f"{dollars(args.max_residual_cents)}")
        return 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
