"""Qualification harness edge probes; no vendor or GUI process executes."""

import hashlib
import json

import pytest
from case_transport import resolve_core_tools
from pdfcraft_consumer import materialized_pdf


def test_core_projection_resolves_bare_or_product_names_and_rejects_ambiguity():
    suffixes = ("native_tools", "native_describe", "native_call")
    for prefix in ("", "figcraft_core__"):
        rows = [{"name": prefix + suffix} for suffix in suffixes]
        assert resolve_core_tools(rows)["native_call"] == prefix + "native_call"
    with pytest.raises(ValueError, match="unambiguous"):
        resolve_core_tools([{"name": name} for name in suffixes] + [{"name": "figcraft_core__native_call"}])


def test_released_native_pid_is_not_read_after_it_leaves_our_direct_children(monkeypatch):
    from pathlib import Path

    from native_acceptance import child_is_same

    monkeypatch.setattr("native_acceptance.owned_children", lambda: set())
    monkeypatch.setattr(
        Path, "read_text", lambda *_a, **_k: pytest.fail("released foreign PID metadata must not be read")
    )
    assert child_is_same({"pid": 123, "start_ticks": 9}) is False


def test_error_receipt_keeps_attached_constructor_cleanup_diagnostics():
    from case_transport import exception_receipt

    error = ValueError("controlled primary")
    error.dcc_mcp_cleanup_errors = [{"phase": "constructor", "type": "RuntimeError", "message": "secondary"}]
    assert exception_receipt(error)["cleanup_errors"] == error.dcc_mcp_cleanup_errors


def producer_fixture(tmp_path):
    root = tmp_path / "producer"
    target = root / "consumer-inputs"
    target.mkdir(parents=True)
    source = target / "owned.pdf"
    source.write_bytes(b"controlled binding fixture, not a native PDF proof")
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    report = {
        "passed": True,
        "fresh_process": True,
        "asset_sync": {"materialized": {"pdf": digest}},
        "reopened_oracles": {"pdf": {"sha256": digest}},
    }
    (root / "native-report.json").write_text(json.dumps(report))
    return root, source, report


def test_consumer_binds_one_materialized_owned_copy_to_both_recorded_digests(tmp_path):
    root, source, report = producer_fixture(tmp_path)
    actual, digest = materialized_pdf(root)
    assert actual == source and digest == report["asset_sync"]["materialized"]["pdf"]
    source.write_bytes(b"changed after producer")
    with pytest.raises(ValueError, match="hash differs"):
        materialized_pdf(root)


def test_consumer_rejects_ambiguous_materializations_and_unqualified_producer(tmp_path):
    root, source, report = producer_fixture(tmp_path)
    (source.parent / "extra.pdf").write_bytes(source.read_bytes())
    with pytest.raises(ValueError, match="exactly one"):
        materialized_pdf(root)
    report["passed"] = False
    (root / "native-report.json").write_text(json.dumps(report))
    with pytest.raises(ValueError, match="successful original"):
        materialized_pdf(root)
