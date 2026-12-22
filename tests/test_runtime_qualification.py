import json
import subprocess
from pathlib import Path

from fetch_qualification_runtime import ARCHIVE_BYTES, ARCHIVE_SHA, CLI_BYTES, CLI_SHA, COMMIT, LICENSES, TAG


def test_qualification_constants_bind_exact_audited_release_source_license_and_cli():
    record = json.loads((Path(__file__).parents[1] / "docs/runtime-qualification.json").read_text())
    assert record["tag"] == TAG == "v0.10.0"
    assert record["source_commit"] == COMMIT == "80f916326fb94f3a88cb24e64f396f564a0ebc06"
    assert (record["archive_bytes"], record["archive_sha256"]) == (ARCHIVE_BYTES, ARCHIVE_SHA)
    cli = record["selected_members"][0]
    assert (cli["bytes"], cli["sha256"]) == (CLI_BYTES, CLI_SHA)
    assert {Path(row["member"]).name: row["sha256"] for row in record["selected_members"][1:]} == LICENSES
    assert record["vendor_executed"] is False and record["cli_extracted_to_disk"] is False


def test_each_persisted_license_matches_qualified_bytes():
    import hashlib

    for name, digest in LICENSES.items():
        data = (Path(__file__).parents[1] / "docs/upstream" / name).read_bytes()
        assert hashlib.sha256(data).hexdigest() == digest


def test_audited_notice_bytes_are_not_rewritten_by_platform_checkout():
    attributes = (Path(__file__).parents[1] / ".gitattributes").read_text().splitlines()
    for name in LICENSES:
        assert f"docs/upstream/{name} -text" in attributes


def test_exact_implementation_source_receipts_match_audited_upstream_blobs():
    """Bind the exact command/property implementation behind the text-geometry fix."""
    import base64
    import hashlib

    receipts = json.loads((Path(__file__).parents[1] / "docs/upstream/source-receipts.json").read_text())
    by_path = {row["path"]: row for row in receipts["files"]}
    for path in ("crates/engine/src/cmd/create.rs", "crates/engine/src/cmd/props.rs"):
        row = by_path[path]
        assert row["source"] == (f"https://github.com/{receipts['repository']}/blob/{COMMIT}/{path}")
        data = base64.b64decode(
            subprocess.run(
                ["gh", "api", f"repos/{receipts['repository']}/git/blobs/{row['github_blob_sha']}", "--jq", ".content"],
                capture_output=True,
                check=True,
            ).stdout
        )
        assert len(data) == row["bytes"]
        assert hashlib.sha256(data).hexdigest() == row["sha256"]


def test_consumer_pins_existing_public_owner_and_the_same_audited_official_runtime():
    import fetch_pdfcraft_consumer_runtime as runtime
    from pdfcraft_consumer import ADAPTER_COMMIT

    record = json.loads((Path(__file__).parents[1] / "docs/pdfcraft-consumer-qualification.json").read_text())
    assert record["adapter_commit"] == ADAPTER_COMMIT == "60374134f3d1fcd0365c79b867291f537671654b"
    assert record["adapter_is_private"] is False
    assert record["source_commit"] == runtime.COMMIT
    assert record["license_receipts"] == runtime.LICENSES
    assert record["archive_bytes"] == runtime.ARCHIVE_BYTES
    assert record["archive_sha256"] == runtime.ARCHIVE_SHA
    assert (record["cli_bytes"], record["cli_sha256"]) == (runtime.CLI_BYTES, runtime.CLI_SHA)
    assert record["local_audit_cli_extracted_to_disk"] is False
