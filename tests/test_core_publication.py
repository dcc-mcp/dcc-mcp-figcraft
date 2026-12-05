"""Real Core JSON bridge with inert save results; no vendor or file mutation."""

import hashlib
import json
import sys

from case_transport import McpClient, resolve_core_tools, tool_value
from test_project import archive_bytes

from dcc_mcp_figcraft import FigCraftMcpServer, native


class InertPeer:
    state = "ready"
    server_info = {"name": "figcraft", "version": "inert-fixture"}

    def __init__(self):
        self.calls = []

    def list_tools(self):
        return [{"name": "save_file", "inputSchema": {"type": "object"}}]

    def call(self, *arguments):
        self.calls.append(arguments)
        return {"isError": False, "content": [{"type": "text", "text": "{}"}]}

    def close(self):
        self.state = "closed"

    def invalidate(self, _):
        self.state = "indeterminate"


def test_saved_native_profile_is_json_safe_through_the_real_core_skill_bridge(monkeypatch, tmp_path):
    raw = archive_bytes()
    monkeypatch.setattr(native, "require_publication_support", lambda: None)
    instance = FigCraftMcpServer(cli=sys.executable, workspace=tmp_path, registry_dir=str(tmp_path / "registry"))
    instance.native.client.close()
    instance.native.client = InertPeer()
    instance.native._nodes = {2: {"type": "frame", "width": 256, "height": 160}}
    monkeypatch.setattr(instance.native.workspace, "read", lambda *_: raw)
    monkeypatch.setattr(
        instance.native.workspace,
        "publish_snapshot",
        lambda name, data: {
            "path": str(tmp_path / name),
            "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
        },
    )
    try:
        handle = instance.start(install_atexit_hook=False)
        client = McpClient(handle.mcp_url())
        client.request(
            "initialize",
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "inert-core-publication-proof", "version": "1"},
            },
        )
        client.request("notifications/initialized", {}, notification=True)
        client.call_raw("load_skill", {"skill_name": "figcraft-core"})
        tool = resolve_core_tools(client.tools())["native_call"]
        raw_response = client.call_raw(tool, {"name": "save_file", "arguments": {"path": "saved.figcraft"}})
        (tmp_path / "core-save-raw.json").write_text(json.dumps(raw_response, indent=2) + "\n")
        assert not raw_response.get("isError"), raw_response
        result = tool_value(raw_response)
        assert result["ok"] is True
        profile = result["project_profile"]
        assert set(profile["nodes"]) == {"1", "2", "3", "4"}
        assert profile["nodes"]["4"]["type"] == "text"
        assert json.loads(json.dumps(profile, allow_nan=False)) == profile
        assert result["artifacts"][0]["sha256"] == hashlib.sha256(raw).hexdigest()
        assert set(instance.native._nodes) == {2} and type(next(iter(instance.native._nodes))) is int
        assert len(instance.native.client.calls) == 1 and instance.native.state == "ready"
    finally:
        instance.stop()
