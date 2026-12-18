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

REPO = "storytold/figcraft"
TAG = "v0.10.0"
COMMIT = "80f916326fb94f3a88cb24e64f396f564a0ebc06"
ARCHIVE = "figcraft-0.10.0-linux-x86_64.tar.gz"
ARCHIVE_SHA = "b3e2ffdab54d203a3f6ed1a0018b8325300bd22dbed6a02f0af6757f3eb669da"
ARCHIVE_BYTES = 88_888_910
SUMS_SHA = "cdac61b03b6990a80795de7d0dee16492bba5c0ca86e19930052241bdf6ef789"
CLI_SHA = "068f270574ff2cfe58c7b38bb75f88757fb1e2d3d268b2824a8f9062b27bc7d0"
CLI_BYTES = 78_163_712
LICENSES = {
    "LICENSE-MIT": "360c12b61568ef50808e731c98ae84110ea6f674dc34ac1ecb05d7abb9a6079a",
    "LICENSE-APACHE": "0d542e0c8804e39aa7f37eb00da5a762149dc682d7829451287e11b938e94594",
    "NOTICE": "85c1df10470b1a4a783585cc4c39b0c5ee7c907b662d3a0ca6767c9e2339764f",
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
            if path.name == "figcraft-cli":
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
        if notices != LICENSES:
            raise ValueError("all audited root licenses and NOTICE must accompany this release")
        if len(matches) != 1 or not matches[0].isfile() or not 0 < matches[0].size <= MAX_CLI:
            raise ValueError("one bounded regular CLI member is required")
        member = matches[0]
        if member.size != CLI_BYTES:
            raise ValueError("pinned CLI length differs")
        stream = source.extractfile(member)
        if stream is None:
            raise ValueError("CLI member could not be read")
        target = output / "figcraft-cli"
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


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("runtime/figcraft-qualification"))
    args = parser.parse_args(argv)
    if platform.system() != "Linux" or platform.machine().lower() not in {"x86_64", "amd64"}:
        parser.error("this qualification runtime is Linux x86_64 only")
    verify_tag()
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
