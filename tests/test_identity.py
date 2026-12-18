import json
import os
import sys
from pathlib import Path

import pytest

from dcc_mcp_figcraft import host
from dcc_mcp_figcraft._mcp_client import StdioMcpConfig
from dcc_mcp_figcraft.cli import main
from dcc_mcp_figcraft.native import NativeSession, SessionConfig


def executable(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"inert identity fixture; never executed")
    path.chmod(0o700)
    return path


def test_simultaneous_product_environment_selects_only_explicit_figcraft(monkeypatch, tmp_path):
    paths = {
        name: executable(tmp_path / name.lower() / "native-cli")
        for name in ("FIGCRAFT_CLI", "SOUNDCRAFT_CLI", "FILMCRAFT_CLI", "DECKCRAFT_CLI", "VECTORCRAFT_CLI")
    }
    for name, path in paths.items():
        monkeypatch.setenv(name, str(path))
    chosen, source = host.resolve_cli()
    assert chosen == paths["FIGCRAFT_CLI"].resolve() and source == "environment"


@pytest.mark.parametrize("value", ["", "   ", "missing-figcraft-cli"])
def test_invalid_figcraft_environment_never_falls_back_to_sibling_or_path(monkeypatch, tmp_path, value):
    monkeypatch.setenv("FIGCRAFT_CLI", value)
    monkeypatch.setenv("SOUNDCRAFT_CLI", str(executable(tmp_path / "soundcraft-cli")))
    monkeypatch.setattr(
        host.shutil, "which", lambda _: pytest.fail("invalid FigCraft configuration must not fall back")
    )
    with pytest.raises((OSError, ValueError)):
        host.resolve_cli()


def test_sibling_environment_alone_does_not_select_a_different_product(monkeypatch, tmp_path):
    monkeypatch.delenv("FIGCRAFT_CLI", raising=False)
    for name in ("SOUNDCRAFT_CLI", "FILMCRAFT_CLI", "DECKCRAFT_CLI", "VECTORCRAFT_CLI"):
        monkeypatch.setenv(name, str(executable(tmp_path / name)))
    monkeypatch.setattr(host.shutil, "which", lambda _: None)
    monkeypatch.setattr(host, "_launcher_directories", lambda: [])
    monkeypatch.setattr(host.sys, "platform", "darwin")
    monkeypatch.setenv("ProgramFiles", str(tmp_path / "empty-programs"))
    assert host.resolve_cli() == (None, "not found")


@pytest.mark.skipif(not hasattr(os, "O_NOFOLLOW"), reason="optional Launcher hint descriptor contract unavailable")
def test_launcher_uses_figcraft_key_and_never_a_sibling_hint(monkeypatch, tmp_path):
    monkeypatch.delenv("FIGCRAFT_CLI", raising=False)
    monkeypatch.setattr(host.shutil, "which", lambda _: None)
    monkeypatch.setattr(host.sys, "platform", "darwin")
    monkeypatch.setenv("ProgramFiles", str(tmp_path / "empty-programs"))
    launcher = tmp_path / "launcher"
    launcher.mkdir()
    fig = executable(tmp_path / "FigCraft/bin/figcraft-cli")
    sibling = executable(tmp_path / "SoundCraft/bin/figcraft-cli")
    monkeypatch.setattr(host, "_launcher_directories", lambda: [launcher])
    manifest = launcher / "installed.json"
    manifest.write_text(json.dumps({"apps": {"soundcraft": {"path": str(sibling.parent.parent)}}}))
    assert host.resolve_cli() == (None, "not found")
    manifest.write_text(
        json.dumps(
            {"apps": {"soundcraft": {"path": str(sibling.parent.parent)}, "figcraft": {"path": str(fig.parent.parent)}}}
        )
    )
    assert host.resolve_cli() == (fig.resolve(), "Launcher hint")


def test_doctor_is_figcraft_location_only_without_native_start(monkeypatch, tmp_path, capsys):
    path = executable(tmp_path / "figcraft-cli")
    monkeypatch.setenv("FIGCRAFT_CLI", str(path))
    assert main(["doctor"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["cli"] == str(path.resolve()) and result["location_source"] == "environment"
    assert result["native_handshake_verified"] is False and result["gui_connected"] is False


def test_native_launch_identity_roots_private_home_and_no_system_fonts(monkeypatch, tmp_path):
    monkeypatch.setenv("GH_TOKEN", "inert-token-fixture")
    monkeypatch.setenv("DECKCRAFT_CLI", "unrelated")
    session = NativeSession(SessionConfig(cli=sys.executable, workspace=tmp_path))
    try:
        config = session.client.config
        assert config.product == "figcraft"
        assert config.args == (
            "mcp",
            "--no-system-fonts",
            "--automation-read-root",
            str(session.workspace.private),
            "--automation-write-root",
            str(session.workspace.private),
        )
        assert config.environment["FIGCRAFT_NO_SYSTEM_FONTS"] == "1"
        assert Path(config.environment["HOME"]).parent == session.workspace.private
        assert not {"GH_TOKEN", "DECKCRAFT_CLI", "SOUNDCRAFT_CLI"}.intersection(config.environment)
        assert session.state == "new"
    finally:
        session.close()


def test_bounded_native_environment_accepts_a_realistic_long_path_and_is_immutable(tmp_path):
    environment = {"PATH": "p" * 5000, "HOME": str(tmp_path)}
    config = StdioMcpConfig(
        product="figcraft", binary=sys.executable, args=["never-run"], cwd=tmp_path, environment=environment
    )
    environment["PATH"] = "changed later"
    assert config.environment["PATH"] == "p" * 5000
    with pytest.raises(TypeError):
        config.environment["HOME"] = "cannot change the child config"
    with pytest.raises(ValueError):
        StdioMcpConfig(
            product="figcraft", binary=sys.executable, args=[], cwd=tmp_path, environment={"HOME": "x" * 4097}
        )
