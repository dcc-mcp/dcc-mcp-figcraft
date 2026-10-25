import copy
import json
import os
import sys

import pytest

from dcc_mcp_figcraft import native


class Peer:
    state = "ready"
    server_info = {"name": "figcraft", "version": "fixture"}

    def __init__(self):
        self.calls = []
        self.result = {"isError": False, "content": []}

    def call(self, name, arguments):
        self.calls.append((name, arguments))
        return copy.deepcopy(self.result)

    def invalidate(self, reason):
        self.state, self.reason = "indeterminate", reason

    def close(self):
        self.state = "closed"


@pytest.mark.skipif(os.name != "posix", reason="actual static input snapshots require POSIX")
def test_valid_input_named_like_old_internal_snapshot_still_stages_and_opens_without_collision(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from test_project import archive_bytes

    source = tmp_path / "admitted-zero.figcraft"
    source.write_bytes(archive_bytes())
    value = native.NativeSession(native.SessionConfig(cli=sys.executable, workspace=tmp_path))
    # Force the first new nonce to collide with the caller's valid name, then
    # return a fresh one. Only filesystem admission runs, no SDK child starts.
    identifiers = iter(["zero", "one"])
    monkeypatch.setattr(native.uuid, "uuid4", lambda: SimpleNamespace(hex=next(identifiers)))
    try:
        result = value.stage_input(source, "admitted-zero.figcraft")
        assert result["logical_name"] == "admitted-zero.figcraft"
        assert value.staged["admitted-zero.figcraft"]["path"].name == "admitted-one.figcraft"
        prepared, output = value._prepare("open_file", {"path": "admitted-zero.figcraft"})
        assert prepared["path"].endswith("admitted-one.figcraft") and output == ("open", "admitted-zero.figcraft")
        assert value.state == "new" and value.client._thread is None
    finally:
        value.close()


@pytest.fixture
def session(monkeypatch, tmp_path):
    value = native.NativeSession(native.SessionConfig(cli=sys.executable, workspace=tmp_path))
    value.client = Peer()
    # Parameter-policy probes only. Actual file mutations retain their real
    # POSIX guard and are covered separately; the fake peer never runs vendor.
    monkeypatch.setattr(native, "require_publication_support", lambda: None)
    value._nodes[2] = {"type": "frame", "width": 256, "height": 160}
    yield value
    value.close()


@pytest.mark.parametrize(
    "operation", ["run_command", "batch", "pointer", "key", "type_text", "screenshot", "plugin_publish", "execute"]
)
def test_generic_ui_code_and_plugin_operations_never_reach_peer(session, operation):
    with pytest.raises(ValueError):
        session.call(operation, {})
    assert session.client.calls == []


@pytest.mark.parametrize(
    "arguments",
    [
        {"type": "image"},
        {"type": "vector", "path": "M0 0 L10 10"},
        {"type": "rectangle", "parent": 999},
        {"type": "rectangle", "parent": 2, "x": 220, "width": 80},
        {"type": "rectangle", "parent": 2, "width": True},
        {"type": "rectangle", "parent": 2, "props": {"fill": {"type": "image"}}},
        {"type": "frame", "props": {"plugin_data": {}}},
        {"type": "frame", "parent": 2},
        {"type": "text", "parent": 2, "text": "original", "props": {"fontFamily": "/outside/font.ttf"}},
        {"type": "text", "parent": 2, "text": "original", "props": {"textAutoResize": "widthAndHeight"}},
        {"type": "text", "parent": 2, "text": "x" * 257},
        {"type": "text", "parent": 2, "text": "original", "props": {"height": 999}},
    ],
)
def test_create_refuses_external_payloads_unbounded_geometry_and_unowned_parent(session, arguments):
    with pytest.raises(ValueError):
        session.call("create_node", arguments)
    assert session.client.calls == []


def test_create_reads_back_actual_identity_geometry_and_text_before_admitting_id(session):
    node = {"id": 3, "type": "TEXT", "x": 16, "y": 16, "width": 200, "height": 32, "characters": "ORBIT / 01"}
    session.client.result = {
        "isError": False,
        "content": [{"type": "text", "text": json.dumps({"id": 3, "node": node})}],
    }
    result = session.call(
        "create_node", {"type": "text", "parent": 2, "x": 16, "y": 16, "width": 200, "height": 32, "text": "ORBIT / 01"}
    )
    assert result["ok"] and 3 in session._nodes
    sent = session.client.calls[0][1]
    assert sent["props"] == {
        "width": 200,
        "height": 32,
        "textAutoResize": "none",
        "fontFamily": "Inter",
        "fontStyle": "Regular",
    }


def test_incorrect_native_readback_preserves_raw_and_revokes_reuse(session):
    raw = {
        "isError": False,
        "content": [{"type": "text", "text": json.dumps({"id": 3, "node": {"id": 3, "type": "RECTANGLE", "x": 999}})}],
    }
    session.client.result = raw
    result = session.call("create_node", {"type": "rectangle", "parent": 2, "width": 16, "height": 16})
    assert result["outcome"] == "indeterminate" and result["native"] == raw and not result["ok"]
    assert session.state == "indeterminate" and 3 not in session._nodes


def test_publication_uses_exact_admitted_snapshot_even_if_native_file_name_changes(session, monkeypatch):
    import hashlib

    admitted = b'<svg><rect width="1" height="1"/></svg>'
    changed = b"<svg><script>unadmitted</script></svg>"
    current, published = [admitted], []

    def read(*_):
        current[0] = changed
        return admitted

    def publish_snapshot(name, data):
        published.append(data)
        return {
            "path": str(session.workspace.root / name),
            "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
        }

    monkeypatch.setattr(session.workspace, "read", read)
    monkeypatch.setattr(session.workspace, "publish_snapshot", publish_snapshot)
    monkeypatch.setattr(session.workspace, "publish", lambda _: pytest.fail("must never re-read the native name"))
    result = session.call("export", {"path": "snapshot.svg", "format": "svg", "ids": [2]})
    assert result["ok"] and current[0] == changed and published == [admitted]
    assert result["artifacts"][0]["sha256"] == hashlib.sha256(admitted).hexdigest()


def test_completed_mutating_native_error_revokes_without_replay_or_hiding_it(session):
    raw = {"isError": True, "content": [{"type": "text", "text": "original partial native failure"}]}
    session.client.result = raw
    result = session.call("create_node", {"type": "frame", "width": 16, "height": 16})
    assert result["outcome"] == "native_error" and result["native"] == raw
    assert session.state == "indeterminate" and len(session.client.calls) == 1


def test_first_real_native_auto_height_mismatch_stays_a_hard_failure_after_mapping_fix(session):
    # Essential fields of the original v0.10 CI response: its first creation
    # auto-sized a requested24-high text layer to15 before applying fixed mode.
    node = {
        "id": 5,
        "type": "TEXT",
        "x": 16,
        "y": 120,
        "width": 224,
        "height": 15,
        "characters": "ORBIT / 01",
        "textAutoResize": "none",
    }
    raw = {"isError": False, "content": [{"type": "text", "text": json.dumps({"id": 5, "node": node})}]}
    session.client.result = raw
    result = session.call(
        "create_node",
        {
            "type": "text",
            "parent": 2,
            "x": 16,
            "y": 120,
            "width": 224,
            "height": 24,
            "text": "ORBIT / 01",
            "props": {"fontSize": 16, "fill": "#202020"},
        },
    )
    sent = session.client.calls[0][1]
    assert sent["height"] == sent["props"]["height"] == 24 and sent["width"] == sent["props"]["width"] == 224
    assert result["native"] == raw and result["outcome"] == "indeterminate"
    assert "geometry readback differs" in result["postcondition_error"]["message"]
    assert session.state == "indeterminate" and len(session.client.calls) == 1


@pytest.mark.parametrize(
    "operation,arguments",
    [
        ("open_file", {"path": "/outside/project.figcraft"}),
        ("open_file", {"path": "unregistered.figcraft"}),
        ("open_file", {"path": "input.figcraft", "variables": "/outside/variables.json"}),
        ("save_file", {"path": "wrong.fig"}),
        ("export", {"path": "file.fig", "format": "fig", "ids": [2]}),
        ("export", {"path": "file.png", "ids": [2, 3]}),
        ("export", {"path": "file.png", "ids": [True]}),
        ("export", {"path": "file.png", "ids": [999]}),
        ("export", {"path": "file.png", "ids": [2], "scale": True}),
        ("export", {"path": "file.png", "ids": [2], "scale": 4}),
        ("export", {"path": "file.svg", "ids": [2], "svgOutlineText": True}),
        ("export", {"path": "file.pdf", "ids": [2], "cmyk": True}),
    ],
)
def test_file_and_export_surface_is_closed_to_unowned_or_unbounded_inputs(session, operation, arguments):
    with pytest.raises((ValueError, RuntimeError)):
        session.call(operation, arguments)
    assert session.client.calls == []


def test_output_collision_is_rejected_before_native_save(session):
    path = session.workspace.root / "existing.figcraft"
    path.write_bytes(b"preserved file")
    with pytest.raises(FileExistsError):
        session.call("save_file", {"path": path.name})
    assert path.read_bytes() == b"preserved file" and session.client.calls == []


@pytest.mark.skipif(os.name == "posix", reason="this verifies the actual unsupported-platform guard")
def test_windows_mutation_guard_runs_before_sdk_initialization(tmp_path):
    value = native.NativeSession(native.SessionConfig(cli=sys.executable, workspace=tmp_path))
    try:
        with pytest.raises(RuntimeError, match="POSIX"):
            value.call("create_node", {"type": "frame"})
        assert value.state == "new" and value.client._thread is None
    finally:
        value.close()


@pytest.mark.parametrize("correct_page", [True, False])
def test_open_requires_actual_page_and_owned_frame_readback_before_ids_are_admitted(session, monkeypatch, correct_page):
    import hashlib

    raw = b"controlled admission boundary probe"
    profile = {
        "page_id": 1,
        "nodes": {
            1: {"type": "page", "width": 0, "height": 0, "x": 0, "y": 0},
            2: {"type": "frame", "width": 256, "height": 160, "x": 32, "y": 48},
        },
    }
    session.staged["input.figcraft"] = {
        "path": session.workspace.path("admitted-0.figcraft"),
        "profile": profile,
        "sha256": hashlib.sha256(raw).hexdigest(),
    }
    monkeypatch.setattr(session.workspace, "read", lambda *_: raw)
    monkeypatch.setattr(native, "inspect_project", lambda _: profile)
    body = {
        "opened": {"warnings": [], "repairs": []},
        "document": {
            "currentPage": 1 if correct_page else 99,
            "pages": [
                {
                    "id": 1,
                    "type": "PAGE",
                    "children": [{"id": 2, "type": "FRAME", "x": 32, "y": 48, "width": 256, "height": 160}],
                }
            ],
        },
    }
    response = {"isError": False, "content": [{"type": "text", "text": json.dumps(body)}]}
    session.client.result = response
    result = session.call("open_file", {"path": "input.figcraft"})
    assert result["native"] == response
    assert result["ok"] is correct_page and session._opened is correct_page
    if correct_page:
        assert session._nodes == profile["nodes"]
    else:
        assert result["outcome"] == "indeterminate" and session.state == "indeterminate"
        assert "page readback" in result["postcondition_error"]["message"]
