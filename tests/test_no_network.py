"""The kit is hermetic: reconciliation runs with sockets disabled."""
import socket

from crm_reconciliation.generator import build_dataset
from crm_reconciliation.reconciler import reconcile


def test_reconcile_uses_no_network(monkeypatch):
    def _blocked(*args, **kwargs):
        raise AssertionError("network access attempted")

    monkeypatch.setattr(socket, "socket", _blocked)
    monkeypatch.setattr(socket, "create_connection", _blocked)
    rec = reconcile(build_dataset())
    assert rec.gap_cents == 33300
