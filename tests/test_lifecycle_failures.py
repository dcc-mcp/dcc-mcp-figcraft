"""Simultaneous primary and cleanup failures remain independently visible."""

import sys

import pytest

from dcc_mcp_figcraft import server
from dcc_mcp_figcraft.native import NativeSession


def fail_primary(*_, **__):
    raise ValueError("controlled primary failure")


def fail_cleanup(*_, **__):
    raise RuntimeError("controlled cleanup failure")


@pytest.mark.parametrize("phase", ["staging", "options"])
def test_constructor_preserves_primary_even_when_native_cleanup_fails(monkeypatch, tmp_path, phase):
    monkeypatch.setattr(NativeSession, "close", fail_cleanup)
    if phase == "staging":
        monkeypatch.setattr(NativeSession, "stage_input", fail_primary)
    else:
        monkeypatch.setattr(server.DccServerOptions, "from_env", fail_primary)
    with pytest.raises(ValueError, match="controlled primary") as caught:
        server.FigCraftMcpServer(
            cli=sys.executable,
            workspace=tmp_path,
            input_paths={"input.figcraft": "fixture"} if phase == "staging" else {},
        )
    assert caught.value.dcc_mcp_cleanup_errors == [
        {"phase": "constructor", "type": "RuntimeError", "message": "controlled cleanup failure"}
    ]


@pytest.mark.parametrize("phase", ["start", "stop"])
def test_start_stop_preserve_primary_and_store_cleanup_separately(monkeypatch, tmp_path, phase):
    instance = server.FigCraftMcpServer(cli=sys.executable, workspace=tmp_path, registry_dir=str(tmp_path / "registry"))
    original = instance.native.close
    monkeypatch.setattr(instance.native, "close", fail_cleanup)
    if phase == "start":
        monkeypatch.setattr(instance.native, "list_tools", fail_primary)
    else:
        monkeypatch.setattr(server.DccServerBase, "stop", fail_primary)
    try:
        with pytest.raises(ValueError, match="controlled primary") as caught:
            if phase == "start":
                instance.start(install_atexit_hook=False)
            else:
                instance.stop()
        assert instance.cleanup_errors == caught.value.dcc_mcp_cleanup_errors
        assert instance.cleanup_errors[0]["phase"] == phase
        assert instance.cleanup_errors[0]["message"] == "controlled cleanup failure"
    finally:
        original()


def test_cleanup_failure_without_primary_is_still_raised_and_recorded(monkeypatch, tmp_path):
    instance = server.FigCraftMcpServer(cli=sys.executable, workspace=tmp_path, registry_dir=str(tmp_path / "registry"))
    original = instance.native.close
    monkeypatch.setattr(instance.native, "close", fail_cleanup)
    try:
        with pytest.raises(RuntimeError, match="controlled cleanup"):
            instance.stop()
        assert instance.cleanup_errors[0]["phase"] == "stop"
    finally:
        original()
