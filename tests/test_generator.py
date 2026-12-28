"""Generator determinism and planted-defect checks."""
import hashlib

from crm_reconciliation.generator import build_dataset, dataset_bytes
from crm_reconciliation.models import crm_day, platform_day

DATASET_MD5 = "4b97be7dc2a2ce14c0808a0ee55f5b70"


def test_dataset_is_deterministic():
    assert dataset_bytes(build_dataset()) == dataset_bytes(build_dataset())
    digest = hashlib.md5(dataset_bytes(build_dataset())).hexdigest()
    assert digest == DATASET_MD5


def test_dataset_has_duplicates_and_unknown_pairs():
    ds = build_dataset()
    ids = [e.event_id for e in ds.platform_events]
    assert len(ids) != len(set(ids))  # duplicates planted
    assert ds.unknown_value_delta_cents == 6800


def test_platform_and_crm_days_use_different_clocks():
    ds = build_dataset()
    t01 = next(e for e in ds.platform_events if e.click_id == "T01")
    o01 = next(o for o in ds.crm_orders if o.click_id == "T01")
    assert platform_day(t01.click_ts_utc).isoformat() == "2026-01-14"
    assert crm_day(o01.order_ts_utc).isoformat() == "2026-01-13"


def test_no_real_data_markers():
    ds = build_dataset()
    assert ds.notes["advertiser"] == "Northwind Nook (fictional)"
    assert all(e.campaign_id.startswith("camp-")
               for e in ds.platform_events)
