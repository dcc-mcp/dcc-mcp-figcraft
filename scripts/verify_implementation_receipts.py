"""Opt-in authenticated check of implementation receipts at the audited upstream commit."""

from __future__ import annotations

import base64
import hashlib
import json
import subprocess
from pathlib import Path

RECEIPTS_PATH = Path(__file__).parents[1] / "docs/upstream/source-receipts.json"
COMMIT = "80f916326fb94f3a88cb24e64f396f564a0ebc06"
IMPLEMENTATION_FILES = (
    "crates/engine/src/cmd/create.rs",
    "crates/engine/src/cmd/props.rs",
)


def gh_api(endpoint):
    return json.loads(
        subprocess.run(
            ["gh", "api", endpoint, "--jq", "."],
            capture_output=True,
            check=True,
            timeout=60,
        ).stdout
    )


def main():
    receipts = json.loads(RECEIPTS_PATH.read_text(encoding="utf-8"))
    repository = receipts["repository"]
    assert repository == "storytold/figcraft"
    assert receipts["commit"] == COMMIT
    by_path = {row["path"]: row for row in receipts["files"]}
    assert len(by_path) == len(receipts["files"])

    tree = gh_api(f"repos/{repository}/git/trees/{COMMIT}?recursive=1")
    entries = {
        row["path"]: row for row in tree["tree"] if row["type"] == "blob" and row["path"] in IMPLEMENTATION_FILES
    }

    for path in IMPLEMENTATION_FILES:
        row = by_path[path]
        assert row["source"] == f"https://github.com/{repository}/blob/{COMMIT}/{path}"
        entry = entries[path]
        assert entry["sha"] == row["github_blob_sha"]
        assert entry["size"] == row["bytes"]
        blob = gh_api(f"repos/{repository}/git/blobs/{entry['sha']}")
        data = base64.b64decode(blob["content"])
        assert blob["encoding"] == "base64" and not blob.get("truncated")
        assert len(data) == row["bytes"]
        assert hashlib.sha256(data).hexdigest() == row["sha256"]


if __name__ == "__main__":
    main()
