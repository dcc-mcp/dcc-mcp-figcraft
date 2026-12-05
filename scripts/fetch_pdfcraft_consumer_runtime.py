"""Fetch one checksum/license-pinned CLI for opt-in Linux CI; never launch it.

The bounded archive-reader pattern is adapted from the MIT SoundCraft/VectorCraft adapters
qualification fetcher. This is a local product script, not a runtime manager.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path, PurePosixPath

REPO = "storytold/pdfcraft"
TAG = "v0.13.0"
COMMIT = "53199fb4fa36f3c95b539add6218c57aeb2f823c"
ARCHIVE = "pdfcraft-cli-0.13.0-linux-x86_64.tar.gz"
ARCHIVE_SHA = "fd40f80157856cadd4348a464ef0acde8f19894d831d78e9823708ecf70a3352"
ARCHIVE_BYTES = 31_200_527
SUMS_SHA = "31de55d310a1aa54f6a71f054200005b8cf1cf830fc5f3c8e417858074541618"
CLI_SHA = "2283260fc06a2cadc32c2836fcdd29ed2996418ab3c03291e01a3d20328d157e"
CLI_BYTES = 63538224
LICENSES = {
    "LICENSE-MIT": "cd7032ea33b71427f188e34ffb4aee9d6868a57fd196037c5c8b2be03a2a0352",
    "LICENSE-APACHE": "0d542e0c8804e39aa7f37eb00da5a762149dc682d7829451287e11b938e94594",
    "NOTICE": "496946cff190a3fec32fe0241ea60d40539c73a9da1865073eb0c73ee822c8d5",
}
MAX_ARCHIVE = 96 * 1024 * 1024
MAX_CLI = 128 * 1024 * 1024


def digest(path):
    result = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def extract_cli(archive, output):
    """Only one regular CLI and the audited notices are read from the archive."""
    with tarfile.open(archive, "r:gz") as source:
        members = source.getmembers()
        if not 0 < len(members) <= 256:
            raise ValueError("unexpected archive member count")
        seen, matches, notices = set(), [], {}
        for member in members:
            path = PurePosixPath(member.name)
            if path.is_absolute() or ".." in path.parts or "\\" in member.name or member.name in seen:
                raise ValueError("unsafe or duplicate archive member")
            seen.add(member.name)
            if member.issym() or member.islnk() or not (member.isfile() or member.isdir()):
                raise ValueError("links/special members are outside the pinned release profile")
            if path.name == "pdfcraft-cli":
                matches.append(member)
            if path.name in LICENSES:
                if path.name in notices or not member.isfile() or member.size > 65536:
                    raise ValueError("unexpected license member")
                stream = source.extractfile(member)
                if stream is None:
                    raise ValueError("license member cannot be read")
                with stream:
                    raw = stream.read(65537)
                if hashlib.sha256(raw).hexdigest() != LICENSES[path.name]:
                    raise ValueError("release license/NOTICE differs from the audited source")
                notices[path.name] = LICENSES[path.name]
        if len(matches) != 1 or not matches[0].isfile() or not 0 < matches[0].size <= MAX_CLI:
            raise ValueError("one bounded regular CLI member is required")
        if notices != LICENSES:
            raise ValueError("all audited root licenses and NOTICE must accompany this release")
        member = matches[0]
        if member.size != CLI_BYTES:
            raise ValueError("pinned CLI length differs")
        stream = source.extractfile(member)
        if stream is None:
            raise ValueError("CLI member could not be read")
        target = output / "pdfcraft-cli"
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
        with stream, os.fdopen(os.open(target, flags, 0o700), "wb") as destination:
            shutil.copyfileobj(stream, destination, length=1024 * 1024)
        if target.stat().st_size != CLI_BYTES or digest(target) != CLI_SHA:
            raise ValueError("CLI hash/size mismatch; nothing will execute")
        return target, member.name


def verify_tag():
    response = subprocess.run(
        ["gh", "api", f"repos/{REPO}/git/ref/tags/{TAG}"],
        check=True,
        capture_output=True,
        timeout=60,
    )
    ref = json.loads(response.stdout)
    if ref.get("object", {}).get("type") != "commit" or ref["object"]["sha"] != COMMIT:
        raise ValueError("official qualification tag no longer identifies the audited source")


def verify_source_notices():
    import base64

    for name, expected in LICENSES.items():
        raw = subprocess.check_output(["gh", "api", f"repos/{REPO}/contents/{name}?ref={COMMIT}"], timeout=30)
        row = json.loads(raw)
        data = base64.b64decode(row["content"], validate=False)
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError("official source license/NOTICE differs")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("runtime/pdfcraft-qualification"))
    args = parser.parse_args(argv)
    if platform.system() != "Linux" or platform.machine().lower() not in {"x86_64", "amd64"}:
        parser.error("this qualification runtime is Linux x86_64 only")
    verify_tag()
    verify_source_notices()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False, mode=0o700)
    with tempfile.TemporaryDirectory(prefix="official-download-", dir=output) as download:
        subprocess.run(
            [
                "gh",
                "release",
                "download",
                TAG,
                "--repo",
                REPO,
                "--pattern",
                ARCHIVE,
                "--pattern",
                "SHA256SUMS.txt",
                "--dir",
                download,
            ],
            check=True,
            timeout=120,
        )
        archive, sums = Path(download) / ARCHIVE, Path(download) / "SHA256SUMS.txt"
        if archive.stat().st_size != ARCHIVE_BYTES or archive.stat().st_size > MAX_ARCHIVE:
            raise ValueError("official archive length differs")
        if not 0 < sums.stat().st_size <= 65536 or digest(archive) != ARCHIVE_SHA or digest(sums) != SUMS_SHA:
            raise ValueError("official archive/checksum file hashes differ; nothing will execute")
        rows = [line.split(maxsplit=1) for line in sums.read_text(encoding="utf-8").splitlines() if line.strip()]
        matches = [row[0] for row in rows if len(row) == 2 and row[1].lstrip(" *") == ARCHIVE]
        if matches != [ARCHIVE_SHA]:
            raise ValueError("pinned archive checksum is missing or ambiguous in official sums")
        cli, member = extract_cli(archive, output)
        receipt = {
            "repository": REPO,
            "tag": TAG,
            "source_commit": COMMIT,
            "archive": ARCHIVE,
            "archive_bytes": ARCHIVE_BYTES,
            "archive_sha256": ARCHIVE_SHA,
            "checksum_file_sha256": SUMS_SHA,
            "cli_member": member,
            "cli_bytes": cli.stat().st_size,
            "cli_sha256": digest(cli),
            "license_receipts": LICENSES,
            "license": "MIT OR Apache-2.0 root code only; NOTICE/fonts/marks retain separate terms",
            "editor_installed_or_launched": False,
        }
        (output / "provenance.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(receipt))


if __name__ == "__main__":
    main()
