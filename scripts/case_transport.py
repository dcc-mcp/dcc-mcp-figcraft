"""Opt-in genuine Core MCP -> FigCraft save/fresh reopen -> static design/AssetSync.

The HTTP request shape follows the MIT PdfCraft acceptance helper. All runtime
ownership, validation and artifacts here belong to this independent product.
"""

from __future__ import annotations

import hashlib
import json
import urllib.request
from pathlib import Path


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check(report, condition, message):
    report["checks"].append({"name": message, "ok": bool(condition)})
    require(condition, message)


def exception_receipt(exc):
    result = {"type": type(exc).__name__, "message": str(exc)[:2000]}
    if getattr(exc, "dcc_mcp_cleanup_errors", None):
        result["cleanup_errors"] = exc.dcc_mcp_cleanup_errors[:16]
    return result


class McpClient:
    def __init__(self, url):
        self.url, self.counter, self.session_id = url, 0, None

    def request(self, method, params, *, notification=False):
        self.counter += 1
        payload = {"jsonrpc": "2.0", "method": method, "params": params}
        if not notification:
            payload["id"] = self.counter
        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        if self.session_id:
            headers["Mcp-Session-Id"] = self.session_id
        request = urllib.request.Request(self.url, data=json.dumps(payload).encode(), headers=headers)
        with urllib.request.urlopen(request, timeout=90) as response:
            self.session_id = response.headers.get("Mcp-Session-Id", self.session_id)
            raw = response.read(16 * 1024 * 1024 + 1)
        require(len(raw) <= 16 * 1024 * 1024, "Core MCP response exceeds this case")
        if notification and not raw:
            return None
        text = raw.decode("utf-8")
        if text.startswith("event:") or text.startswith("data:"):
            packets = [json.loads(line[5:].strip()) for line in text.splitlines() if line.startswith("data:")]
            packets = [packet for packet in packets if packet.get("id") == payload.get("id")]
            require(len(packets) == 1, "one matching MCP response is required")
            message = packets[0]
        else:
            message = json.loads(text)
        require(message.get("id") == payload.get("id"), "Core MCP response id differs")
        if "error" in message:
            error = RuntimeError(message["error"])
            error.response = message
            raise error
        return message["result"]

    def call_raw(self, name, arguments):
        return self.request("tools/call", {"name": name, "arguments": arguments})

    def tools(self):
        found, cursor, seen = [], None, set()
        for _ in range(32):
            result = self.request("tools/list", {"cursor": cursor} if cursor else {})
            found.extend(result["tools"])
            require(len(found) <= 1024, "Core tool catalog exceeds this case")
            cursor = result.get("nextCursor")
            if not cursor:
                return found
            require(cursor not in seen, "Core tool pagination repeated")
            seen.add(cursor)
        raise ValueError("Core tool pagination exceeds this case")


def tool_value(raw):
    require(not raw.get("isError", False), "MCP tool returned a completed error")
    if "structuredContent" in raw:
        result = raw["structuredContent"]
    else:
        texts = [item["text"] for item in raw.get("content", []) if item.get("type") == "text"]
        require(len(texts) == 1, "one structured tool result is required")
        result = json.loads(texts[0])
    return result["result"] if isinstance(result, dict) and "result" in result else result


def native_value(result):
    native = result["native"]
    if "structuredContent" in native and native["structuredContent"] is not None:
        return native["structuredContent"]
    texts = [item["text"] for item in native.get("content", []) if item.get("type") == "text"]
    require(len(texts) == 1, "one JSON official native result is required")
    return json.loads(texts[0])


def resolve_core_tools(rows):
    """Use this verified instance's actual Core projection, rejecting ambiguity."""
    names = [row["name"] for row in rows]
    result = {}
    for suffix in ("native_tools", "native_describe", "native_call"):
        selected = [name for name in names if name in {suffix, "figcraft_core__" + suffix}]
        require(len(selected) == 1, "one unambiguous FigCraft tool projection required: " + suffix)
        result[suffix] = selected[0]
    return result
