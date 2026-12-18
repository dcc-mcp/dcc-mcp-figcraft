"""Inert manifest reads exercise location interpretation on every platform."""

import io
import json
import os
import stat
from types import SimpleNamespace

import pytest

from dcc_mcp_figcraft import host


@pytest.mark.parametrize("kind", ["product-directory", "gui-file"])
def test_launcher_distinguishes_product_named_directory_from_gui_file(monkeypatch, tmp_path, kind):
    launcher = tmp_path / "launcher"
    launcher.mkdir()
    product = tmp_path / "FigCraft"
    binary = product / "bin" / "figcraft-cli"
    binary.parent.mkdir(parents=True)
    binary.write_bytes(b"inert explicit CLI location, never executed")
    binary.chmod(0o700)
    recorded = product
    if kind == "gui-file":
        recorded = binary.parent / "FigCraft"
        recorded.write_bytes(b"inert GUI location, never executed")
    raw = json.dumps({"apps": {"figcraft": {"path": str(recorded)}}}).encode()
    monkeypatch.delenv("FIGCRAFT_CLI", raising=False)
    monkeypatch.setattr(host.shutil, "which", lambda _: None)
    monkeypatch.setattr(host, "_launcher_directories", lambda: [launcher])
    # Pure byte-stream fixtures do not emulate or qualify kernel no-follow
    # support. POSIX descriptor behavior is tested separately in the real OS.
    with monkeypatch.context() as scoped:
        scoped.setattr(os, "O_NOFOLLOW", getattr(os, "O_NOFOLLOW", 0), raising=False)
        scoped.setattr(os, "O_NONBLOCK", getattr(os, "O_NONBLOCK", 0), raising=False)
        scoped.setattr(os, "open", lambda *_a, **_k: 123)
        scoped.setattr(os, "fstat", lambda _: SimpleNamespace(st_mode=stat.S_IFREG, st_size=len(raw)))
        scoped.setattr(os, "fdopen", lambda *_a, **_k: io.BytesIO(raw))
        scoped.setattr(os, "close", lambda _: None)
        assert host.resolve_cli() == (binary.resolve(), "Launcher hint")
