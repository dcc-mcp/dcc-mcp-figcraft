"""Read/render the exact FigCraft AssetSync PDF through the existing PdfCraft adapter.

No upstream PDF command is called directly. The existing adapter's reviewed
batch owns its separate CLI process. No consumer code is pushed to its public
repository and no document id is reused between native batch invocations.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
from pathlib import Path

from case_transport import McpClient, check, exception_receipt, require, sha, tool_value
from design_oracle import HEIGHT, WIDTH, inspect_pdf, inspect_png
from fetch_pdfcraft_consumer_runtime import CLI_SHA

ADAPTER_COMMIT = "60374134f3d1fcd0365c79b867291f537671654b"


def materialized_pdf(producer):
    producer = producer.resolve(strict=True)
    report = json.loads((producer / "native-report.json").read_text())
    require(
        report.get("passed") is True and report.get("fresh_process") is True,
        "successful original FigCraft proof required",
    )
    expected = report["asset_sync"]["materialized"]["pdf"]
    root = producer / "consumer-inputs"
    candidates = [path for path in root.iterdir() if path.suffix == ".pdf"]
    require(len(candidates) == 1, "exactly one Core-materialized PDF required")
    source = candidates[0]
    require(
        not source.is_symlink()
        and source.resolve(strict=True).parent == root.resolve(strict=True)
        and source.is_file()
        and 0 < source.stat().st_size <= 8 * 1024 * 1024,
        "bounded owned materialized PDF required",
    )
    require(
        sha(source) == expected == report["reopened_oracles"]["pdf"]["sha256"], "materialized native PDF hash differs"
    )
    return source, expected


def exercise(args, report):
    from dcc_mcp_pdfcraft.server import PdfCraftMcpServer

    source, expected = materialized_pdf(args.producer)
    report["input_sha256"] = expected
    report["input_oracle"] = inspect_pdf(source)
    target = args.output / "orbit-input.pdf"
    with source.open("rb") as input_stream, target.open("xb") as output:
        shutil.copyfileobj(input_stream, output)
    check(report, sha(target) == expected, "consumer owns an exact copy of the Core materialization")
    instance, port = None, None
    try:
        instance = PdfCraftMcpServer(
            port=0,
            gateway_port=0,
            registry_dir=str(args.output / "registry"),
            enable_gateway_failover=False,
            enable_file_logging=False,
            enable_job_persistence=False,
            enable_telemetry=False,
            enable_checkpoint_persistence=False,
            enable_checkpoint_tools=False,
            cli_binary=str(args.pdfcraft_cli),
            root=str(args.output),
            control_file=None,
        )
        handle = instance.start(install_atexit_hook=False)
        port = handle.port
        client = McpClient(handle.mcp_url())
        report["initialize"] = client.request(
            "initialize",
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "figcraft-pdfcraft-consumer", "version": "1"},
            },
        )
        client.request("notifications/initialized", {}, notification=True)
        check(
            report,
            report["initialize"]["serverInfo"]["name"] == "dcc-mcp-pdfcraft",
            "genuine existing PdfCraft Core identity",
        )
        report["skill_load_raw"] = client.call_raw("load_skill", {"skill_name": "pdfcraft-core"})
        check(report, tool_value(report["skill_load_raw"])["loaded"] is True, "existing typed PdfCraft Skill loaded")
        report["tools"] = client.tools()
        selected = [
            row["name"]
            for row in report["tools"]
            if row["name"] in {"execute_pdfcraft_batch", "pdfcraft_core__execute_pdfcraft_batch"}
        ]
        check(report, len(selected) == 1, "exact existing reviewed PdfCraft batch tool discovered")
        steps = [
            {"tool": "doc_open", "args": {"path": target.name}},
            {"tool": "doc_info", "args": {"doc": 1}},
            {"tool": "page_render", "args": {"doc": 1, "page": 1, "dpi": 72}, "out": "orbit-native-readback.png"},
            {"tool": "doc_close", "args": {"doc": 1}},
        ]
        report["requested_steps"] = steps
        report["batch_raw"] = client.call_raw(selected[0], {"steps": steps})
        value = tool_value(report["batch_raw"])
        # The existing PdfCraft dispatch owns an action/result envelope.
        payload = value["result"] if "result" in value else value
        report["native_readback"] = payload
        check(
            report,
            len(payload["steps"]) == 4 and len(payload["outputs"]) == 1,
            "four actual native PDF operations and one render completed",
        )
        opened, info, _, closed = payload["steps"]
        check(
            report,
            opened["doc"] == 1 and opened["pages"] == 1 and closed["closed"] == 1,
            "one fresh owned batch opened and closed the original PDF",
        )
        pages = info["pages"]
        check(
            report,
            len(pages) == 1
            and pages[0]["page"] == 1
            and pages[0]["rotation"] == 0
            and pages[0]["width"] == WIDTH
            and pages[0]["height"] == HEIGHT,
            "native consumer page geometry readback matches",
        )
        check(
            report,
            not info.get("has_javascript")
            and not info.get("links")
            and not info.get("attachments")
            and not info.get("warnings")
            and not info.get("repairs"),
            "consumer readback reports no active payload or repair",
        )
        output = payload["outputs"][0]
        rendered = Path(output["path"])
        check(
            report,
            rendered.resolve(strict=True) == (args.output / "orbit-native-readback.png").resolve(strict=True)
            and not rendered.is_symlink()
            and rendered.stat().st_size == output["bytes"]
            and sha(rendered) == output["sha256"],
            "native consumer render is the exact new owned published artifact",
        )
        report["render_oracle"] = inspect_png(rendered)
        check(
            report,
            sha(source) == expected and sha(target) == expected,
            "native PDF consumption preserves both input copies",
        )
        report["native_steps_returned"], report["mcp_requests_including_notifications"] = 4, client.counter
    except BaseException as exc:
        report["primary_error"] = exception_receipt(exc)
        if hasattr(exc, "response"):
            report["protocol_error"] = exc.response
        raise
    finally:
        if instance is not None:
            try:
                instance.stop()
                if port:
                    with socket.socket() as probe:
                        check(report, probe.connect_ex(("127.0.0.1", port)) != 0, "owned PdfCraft Core listener closed")
            except BaseException as exc:
                report["cleanup_error"] = exception_receipt(exc)
    require("cleanup_error" not in report, "consumer cleanup failed")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--producer", type=Path, required=True)
    parser.add_argument("--pdfcraft-source", type=Path, required=True)
    parser.add_argument("--pdfcraft-cli", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    if os.name != "posix":
        parser.error("native consumer publication is qualified on Linux only")
    args.output = args.output.resolve()
    args.pdfcraft_cli = args.pdfcraft_cli.resolve(strict=True)
    args.output.mkdir(parents=True, mode=0o700, exist_ok=False)
    report = {
        "passed": False,
        "checks": [],
        "gui_verified": False,
        "adapter_repository": "dcc-mcp/dcc-mcp-pdfcraft",
        "adapter_commit": ADAPTER_COMMIT,
        "native_batch_processes": 1,
        "no_cross_batch_document_id_reuse": True,
    }
    try:
        actual = subprocess.check_output(
            ["git", "-C", str(args.pdfcraft_source), "rev-parse", "HEAD"], text=True
        ).strip()
        check(
            report,
            actual == ADAPTER_COMMIT,
            "existing public consumer adapter checkout matches the exact reviewed head",
        )
        check(
            report, sha(args.pdfcraft_cli) == CLI_SHA, "consumer executable matches the existing qualified official CLI"
        )
        exercise(args, report)
        report["passed"] = True
    except BaseException as exc:
        report["error"] = exception_receipt(exc)
    finally:
        (args.output / "consumer-report.json").write_text(json.dumps(report, indent=2) + "\n")
        print(json.dumps({"passed": report["passed"], "checks": len(report["checks"]), "error": report.get("error")}))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
