"""Opt-in Linux proof through genuine Core/Skill/SDK, never a desktop attach."""

from __future__ import annotations

import argparse
import json
import os
import socket
import tempfile
from importlib.metadata import version
from pathlib import Path

from case_transport import (
    McpClient,
    check,
    exception_receipt,
    native_value,
    require,
    resolve_core_tools,
    sha,
    tool_value,
)
from design_oracle import LAYERS, TITLE, inspect_native, inspect_pdf, inspect_png, inspect_svg
from fetch_qualification_runtime import CLI_BYTES, CLI_SHA, COMMIT, LICENSES, REPO, TAG


def owned_children():
    children = set()
    tasks = list(Path("/proc/self/task").iterdir())
    require(len(tasks) <= 1024, "own task count exceeds the qualification bound")
    for task in tasks:
        try:
            raw = (task / "children").read_text()
        except FileNotFoundError:
            continue
        require(len(raw) <= 16384, "own children record exceeds the qualification bound")
        values = raw.split()
        require(all(value.isdecimal() and int(value) > 0 for value in values), "invalid direct-own child record")
        children.update(values)
    require(len(children) <= 1024, "own child count exceeds the qualification bound")
    return children


def require_owned(pid):
    require(pid in owned_children(), "native PID is no longer a direct own child; metadata lookup refused")


def owned_child(binary, workspace, before=None):
    """Prove a new direct child before every bounded metadata read.

    The gate pattern follows the independently reviewed GridCraft case. After
    release, the helper below reads only our direct-child set, never old PID
    metadata. Neither helper enumerates or terminates an existing host.
    """
    new = owned_children() - (before or set())
    require(len(new) == 1, "one newly owned native child must be running")
    pid = next(iter(new))
    root = Path("/proc") / pid

    def identity():
        require_owned(pid)
        raw = (root / "stat").read_text()
        require(len(raw) <= 16384, "owned stat record exceeds the qualification bound")
        fields = raw.rsplit(")", 1)[1].split()
        require(len(fields) >= 20 and raw.split(" ", 1)[0] == pid, "owned stat record is incomplete or differs")
        parent, birth = int(fields[1]), int(fields[19])
        require(
            parent == os.getpid() and birth > 0 and fields[0] not in {"Z", "X", "x"},
            "native child parent/birth/live identity differs",
        )
        return parent, birth

    parent, birth = identity()
    require_owned(pid)
    require((root / "exe").resolve() == binary, "owned native executable differs")
    require_owned(pid)
    require((root / "cwd").resolve() == workspace, "owned native private working directory differs")
    require(identity() == (parent, birth), "owned native birth identity changed during metadata reads")
    require_owned(pid)
    return {
        "pid": int(pid),
        "parent_pid": parent,
        "start_ticks": birth,
        "executable_sha256": sha(binary),
        "identity_verified": True,
    }


def child_is_same(identity):
    # After SDK close do not read stat/exe/cwd of a released, possibly reused PID.
    # Conservatively fail cleanup if that PID is still one of our direct children.
    return str(identity["pid"]) in owned_children()


def phase(args, label, report, *, source=None, frame_id=None):
    from dcc_mcp_figcraft import FigCraftMcpServer

    directory = args.output / label
    directory.mkdir(mode=0o700)
    record = {"name": label, "calls": []}
    report["phases"].append(record)
    instance, port, result = None, None, {}
    with tempfile.TemporaryDirectory(prefix="core-registry-", dir=directory) as registry:
        try:
            instance = FigCraftMcpServer(
                cli=args.figcraft_cli,
                workspace=directory,
                input_paths={"input.figcraft": source} if source else {},
                registry_dir=registry,
            )
            children_before = owned_children()
            handle = instance.start(install_atexit_hook=False)
            port = handle.port
            record["native_child"] = owned_child(args.figcraft_cli, instance.native.workspace.private, children_before)
            record["automation_roots"] = list(instance.native.client.config.args)
            record["input_receipts"] = instance.input_receipts
            client = McpClient(handle.mcp_url())
            record["initialize"] = client.request(
                "initialize",
                {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "independent-figcraft-proof", "version": "1"},
                },
            )
            client.request("notifications/initialized", {}, notification=True)
            check(
                report,
                record["initialize"]["serverInfo"]["name"] == "dcc-mcp-figcraft",
                "genuine FigCraft Core identity",
            )
            record["skill_load_raw"] = client.call_raw("load_skill", {"skill_name": "figcraft-core"})
            check(
                report, tool_value(record["skill_load_raw"])["loaded"] is True, "packaged typed FigCraft Skill loaded"
            )
            record["core_tools"] = client.tools()
            projection = resolve_core_tools(record["core_tools"])
            record["resolved_tools"] = projection
            declared = next(row for row in record["core_tools"] if row["name"] == projection["native_call"])
            check(
                report,
                set(declared["inputSchema"]["properties"]["name"]["enum"])
                == {"inspect_document", "get_node", "create_node", "open_file", "save_file", "export"},
                "actual Core tools/list exposes the six-operation typed enum",
            )
            record["catalog_raw"] = client.call_raw(projection["native_tools"], {})
            catalog = tool_value(record["catalog_raw"])
            check(report, instance.native.server_info["name"] == "figcraft", "official headless FigCraft identity")
            record["native_tool_count"] = len(catalog["tools"])
            check(report, len(catalog["tools"]) == 18, "qualified native catalog contains18 tools")

            def call(name, arguments):
                attempt = {"tool": name, "arguments": arguments, "state": "started"}
                record["calls"].append(attempt)
                try:
                    attempt["raw"] = client.call_raw(projection["native_call"], {"name": name, "arguments": arguments})
                    value = tool_value(attempt["raw"])
                    attempt["result"], attempt["state"] = value, "returned"
                    check(
                        report,
                        value.get("ok") is True and value.get("outcome") == "completed",
                        "native completed: " + name,
                    )
                    for item in value.get("artifacts", []):
                        path = Path(item["path"])
                        check(
                            report,
                            path.parent == directory
                            and not path.is_symlink()
                            and path.is_file()
                            and path.stat().st_size == item["bytes"]
                            and sha(path) == item["sha256"],
                            "published artifact remains owned and matches its receipt",
                        )
                    return value
                except BaseException as exc:
                    attempt["error"], attempt["state"] = exception_receipt(exc), "failed"
                    if hasattr(exc, "response"):
                        attempt["protocol_error"] = exc.response
                    raise

            if source is None:
                result["blank"] = call("inspect_document", {"depth": 4, "allPages": True})
                for name, (kind, x, y, width, height, fill) in LAYERS.items():
                    arguments = {
                        "type": kind,
                        "x": x,
                        "y": y,
                        "width": width,
                        "height": height,
                        "name": name,
                        "props": {"fill": fill},
                    }
                    if kind != "frame":
                        arguments["parent"] = frame_id
                    if kind == "text":
                        arguments.update(text=TITLE, props={"fill": fill, "fontSize": 16})
                    created = call("create_node", arguments)
                    if kind == "frame":
                        frame_id = native_value(created)["id"]
            else:
                result["open"] = call("open_file", {"path": "input.figcraft"})
            result["inspect"] = call("inspect_document", {"depth": 4, "allPages": True})
            result["frame"] = call("get_node", {"id": frame_id, "depth": 4})
            result["save"] = call("save_file", {"path": "orbit.figcraft"})
            for fmt in ("svg", "png", "pdf"):
                result[fmt] = call("export", {"path": "orbit." + fmt, "format": fmt, "ids": [frame_id], "scale": 1})
            result["frame_id"] = frame_id
            record["core_instance_id"] = instance.instance_id
            record["mcp_requests_including_notifications"] = client.counter
        except BaseException as exc:
            record["error"] = exception_receipt(exc)
            raise
        finally:
            if instance is not None:
                try:
                    instance.stop()
                    check(
                        report,
                        instance.native.state == "closed" and not instance.native.client._thread.is_alive(),
                        "owned native SDK session and owner thread closed",
                    )
                    if "native_child" in record:
                        check(
                            report,
                            not child_is_same(record["native_child"]),
                            "exact owned native child released from our direct children",
                        )
                    if port:
                        with socket.socket() as probe:
                            check(report, probe.connect_ex(("127.0.0.1", port)) != 0, "owned Core listener closed")
                except BaseException as exc:
                    record["cleanup_error"] = exception_receipt(exc)
                    report.setdefault("cleanup_errors", []).append(record["cleanup_error"])
                record["server_cleanup_errors"] = instance.cleanup_errors
    require("cleanup_error" not in record, "owned phase cleanup failed")
    return result


def sync_assets(output, report):
    from dcc_mcp_core import AssetSyncConflictError, FileAssetSyncStore

    store = FileAssetSyncStore(output / "asset-store")
    target = output / "consumer-inputs"
    target.mkdir(mode=0o700)
    manifests, paths = {}, {}
    for fmt, mime in (("png", "image/png"), ("pdf", "application/pdf")):
        source = output / "fresh-reopen" / ("orbit." + fmt)
        revision = store.publish(
            source,
            channel_id="figcraft-pdfcraft",
            asset_id="orbit-" + fmt,
            format=fmt,
            mime=mime,
            expected_head_revision=0,
            metadata={"producer": "FigCraft0.10.0", "purpose": "original interoperability acceptance"},
        )
        manifest = revision.to_dict()
        check(
            report,
            revision.revision == 1 and revision.digest == "sha256:" + sha(source),
            "Core AssetSync revision1 retains exact " + fmt + " digest",
        )
        check(
            report,
            str(source) not in json.dumps(manifest) and str(output) not in json.dumps(manifest),
            "Core AssetSync manifest is path-free",
        )
        conflict = False
        try:
            store.publish(
                source,
                channel_id="figcraft-pdfcraft",
                asset_id="orbit-" + fmt,
                format=fmt,
                mime=mime,
                expected_head_revision=0,
            )
        except AssetSyncConflictError:
            conflict = True
        check(
            report,
            conflict and store.read_head("figcraft-pdfcraft", "orbit-" + fmt).to_dict() == manifest,
            "stale asset revision conflicts without changing the head",
        )
        paths[fmt] = store.materialize(revision, target)
        check(
            report, paths[fmt].parent == target and sha(paths[fmt]) == sha(source), "consumer materializes exact " + fmt
        )
        manifests[fmt] = manifest
    report["asset_sync"] = {"manifests": manifests, "materialized": {key: sha(path) for key, path in paths.items()}}
    (output / "asset-sync-revisions.json").write_text(json.dumps(manifests, indent=2) + "\n")
    return paths


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--figcraft-cli", required=True, type=Path)
    parser.add_argument("--provenance", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    if os.name != "posix" or not Path("/proc/self/task").is_dir():
        parser.error("this opt-in qualification requires Linux owned-child evidence")
    args.figcraft_cli = args.figcraft_cli.resolve(strict=True)
    args.output = args.output.resolve()
    args.output.mkdir(parents=True, exist_ok=False, mode=0o700)
    report = {
        "passed": False,
        "checks": [],
        "phases": [],
        "gui_verified": False,
        "system_fonts_used": False,
        "sample_label": "Original interoperability acceptance card; not final promotional material",
        "transport": "Core HTTP MCP -> typed Skill -> official Python SDK -> owned official FigCraft CLI",
        "experimental_fig_compatibility_claimed": False,
        "source_zip_byte_identity_claimed": False,
    }
    try:
        provenance = json.loads(args.provenance.read_text())
        report["runtime_provenance"] = provenance
        check(
            report,
            (provenance["repository"], provenance["tag"], provenance["source_commit"]) == (REPO, TAG, COMMIT)
            and provenance["license_receipts"] == LICENSES,
            "audited official tag/source/license receipts match",
        )
        check(
            report,
            sha(args.figcraft_cli) == CLI_SHA and args.figcraft_cli.stat().st_size == CLI_BYTES,
            "actual executable bytes match the pinned audited CLI",
        )
        report["package_versions"] = {name: version(name) for name in ("dcc-mcp-core", "mcp", "dcc-mcp-figcraft")}
        created = phase(args, "create", report)
        first = args.output / "create"
        report["initial_oracles"] = {
            "native": inspect_native(first / "orbit.figcraft"),
            "png": inspect_png(first / "orbit.png"),
            "svg": inspect_svg(first / "orbit.svg"),
            "pdf": inspect_pdf(first / "orbit.pdf"),
        }
        reopened = phase(args, "fresh-reopen", report, source=first / "orbit.figcraft", frame_id=created["frame_id"])
        second = args.output / "fresh-reopen"
        report["reopened_oracles"] = {
            "native": inspect_native(second / "orbit.figcraft"),
            "png": inspect_png(second / "orbit.png", first / "orbit.png"),
            "svg": inspect_svg(second / "orbit.svg"),
            "pdf": inspect_pdf(second / "orbit.pdf"),
        }
        check(
            report,
            report["initial_oracles"]["native"]["layers"] == report["reopened_oracles"]["native"]["layers"],
            "independent original/fresh native geometry and editable text models match",
        )
        check(
            report,
            native_value(created["frame"]) == native_value(reopened["frame"]),
            "actual fresh-process native frame tree exactly matches the authored inspection",
        )
        a, b = (item["native_child"] for item in report["phases"])
        check(
            report,
            (a["pid"], a["start_ticks"]) != (b["pid"], b["start_ticks"]),
            "fresh reopen uses a distinct owned native process identity",
        )
        report["fresh_process"] = True
        report["native_calls"] = sum(len(item["calls"]) for item in report["phases"])
        sync_assets(args.output, report)
        report["passed"] = True
    except BaseException as exc:
        report["error"] = exception_receipt(exc)
    finally:
        (args.output / "native-report.json").write_text(json.dumps(report, indent=2) + "\n")
        print(json.dumps({"passed": report["passed"], "checks": len(report["checks"]), "error": report.get("error")}))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
