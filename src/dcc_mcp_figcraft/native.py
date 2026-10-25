"""FigCraft-only static design policy around one owned official SDK session."""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import uuid
from dataclasses import dataclass
from pathlib import Path
from threading import RLock

from ._mcp_client import ManagedMcpSession, StdioMcpConfig
from .formats import inspect_png, inspect_svg
from .host import resolve_cli
from .project import MAX_PROJECT_BYTES, admitted_snapshot, inspect_project, number, text
from .workspace import Workspace, logical_name, require_publication_support

REVIEWED_TOOLS = frozenset({"inspect_document", "get_node", "create_node", "open_file", "save_file", "export"})
_HEX = re.compile(r"#[0-9a-fA-F]{6}(?:[0-9a-fA-F]{2})?\Z")


@dataclass(frozen=True)
class SessionConfig:
    cli: str | Path | None
    workspace: str | Path
    timeout: float = 30


def integer(value, minimum=0, maximum=1024):
    number(value, minimum, maximum)
    if type(value) is not int:
        raise ValueError("integer geometry or native id required")
    return value


def native_json(result):
    content = result.get("content", [])
    blocks = [row.get("text") for row in content if row.get("type") == "text"]
    if len(blocks) != 1 or not isinstance(blocks[0], str):
        raise ValueError("one structured native text result is required")
    return json.loads(blocks[0])


class NativeSession:
    def __init__(self, config: SessionConfig):
        self.config, self._lock = config, RLock()
        self.binary, self.binary_source = resolve_cli(config.cli)
        if self.binary is None:
            raise FileNotFoundError("FigCraft CLI not found; configure FIGCRAFT_CLI or cli explicitly")
        self.workspace = Workspace(Path(config.workspace))
        self.staged = {}
        self._nodes, self._attempts, self._modified, self._opened = {}, 0, False, False
        root = str(self.workspace.private)
        home = self.workspace.private / "home"
        home.mkdir(mode=0o700)
        environment = {
            key: value for key, value in os.environ.items() if key in {"PATH", "SYSTEMROOT", "WINDIR", "LANG", "LC_ALL"}
        }
        environment.update(
            HOME=str(home),
            XDG_CONFIG_HOME=str(home / "config"),
            XDG_DATA_HOME=str(home / "data"),
            XDG_CACHE_HOME=str(home / "cache"),
            XDG_STATE_HOME=str(home / "state"),
            FIGCRAFT_NO_SYSTEM_FONTS="1",
            RAYON_NUM_THREADS="2",
        )
        self.client = ManagedMcpSession(
            StdioMcpConfig(
                product="figcraft",
                binary=self.binary,
                args=["mcp", "--no-system-fonts", "--automation-read-root", root, "--automation-write-root", root],
                cwd=root,
                timeout=config.timeout,
                environment=environment,
            )
        )

    @property
    def state(self):
        return self.client.state

    @property
    def server_info(self):
        return self.client.server_info

    def list_tools(self):
        with self._lock:
            return [dict(row, adapter_callable=row["name"] in REVIEWED_TOOLS) for row in self.client.list_tools()]

    def describe_tool(self, name):
        with self._lock:
            return dict(self.client.describe_tool(name), adapter_callable=name in REVIEWED_TOOLS)

    def stage_input(self, source, name=None):
        with self._lock:
            if self.state not in {"new", "ready"} or len(self.staged) >= 4:
                raise RuntimeError("input staging is unavailable or exceeds four static projects")
            source = Path(source)
            name = logical_name(name or source.name)
            if source.suffix != ".figcraft" or Path(name).suffix != ".figcraft" or name in self.staged:
                raise ValueError("only new explicitly selected .figcraft logical inputs are admitted")
            if source.is_symlink() or not 0 < source.stat().st_size <= MAX_PROJECT_BYTES:
                raise ValueError("input must be a bounded regular native project, never a link")
            original = self.workspace.stage(source, name)
            raw = self.workspace.read(name, MAX_PROJECT_BYTES)
            admitted, profile = admitted_snapshot(raw)
            # Caller-selected valid input names must never collide with a
            # fixed internal snapshot basename. O_EXCL remains authoritative.
            for _ in range(8):
                snapshot = logical_name("admitted-" + uuid.uuid4().hex + ".figcraft")
                try:
                    receipt = self.workspace.write_new(snapshot, admitted)
                    break
                except FileExistsError:
                    continue
            else:
                raise FileExistsError("could not allocate a fresh admitted snapshot")
            self.staged[name] = {"path": self.workspace.path(snapshot), "profile": profile, "sha256": receipt["sha256"]}
            return {
                "logical_name": name,
                "source_artifact": original,
                "admitted_snapshot": receipt,
                "source_zip_byte_identity_claimed": False,
                "detail": "validated document-only snapshot; original retained; preview/history/assets not forwarded",
            }

    def _prepare(self, name, arguments):
        if name not in REVIEWED_TOOLS:
            raise ValueError("native tool is outside this adapter's reviewed static design subset")
        if not isinstance(arguments, dict) or len(json.dumps(arguments, allow_nan=False).encode()) > 16384:
            raise ValueError("bounded native argument object required")
        args = copy.deepcopy(arguments)
        allowed = {
            "inspect_document": {"depth", "allPages"},
            "get_node": {"id", "depth"},
            "create_node": {"type", "x", "y", "width", "height", "parent", "name", "text", "props"},
            "open_file": {"path"},
            "save_file": {"path"},
            "export": {"path", "format", "ids", "scale", "contentsOnly", "includeBoundingBox", "svgOutlineText"},
        }[name]
        if set(args) - allowed:
            raise ValueError("arguments contain unreviewed native parameters")
        if name in {"inspect_document", "get_node"}:
            integer(args.get("depth", 4), 0, 4)
            if name == "inspect_document":
                if type(args.get("allPages", True)) is not bool:
                    raise ValueError("allPages must be a boolean")
                return args, None
            identifier = integer(args.get("id"), 1, 100000)
            if identifier not in self._nodes:
                raise ValueError("get_node accepts only this session's admitted/created layer ids")
            return args, None
        require_publication_support()
        if name == "create_node":
            if self._attempts >= 32 or len(self._nodes) >= 33:
                raise ValueError("this static workflow admits at most32 creation attempts/layers")
            kind = args.get("type")
            if kind not in {"frame", "rectangle", "text"}:
                raise ValueError("only static frames, rectangles and fixed text are admitted")
            for key, default in (("x", 0), ("y", 0), ("width", 100), ("height", 100)):
                args[key] = integer(args.get(key, default), 1 if key in {"width", "height"} else 0)
            text(args.get("name", "DCC " + kind), 80)
            if kind == "frame":
                if "parent" in args or "text" in args:
                    raise ValueError("frames are top-level and cannot hold text payloads")
            else:
                parent = integer(args.get("parent"), 1, 100000)
                frame = self._nodes.get(parent)
                if not frame or frame["type"] != "frame":
                    raise ValueError("shape/text parent must be a frame created/admitted in this session")
                if args["x"] + args["width"] > frame["width"] or args["y"] + args["height"] > frame["height"]:
                    raise ValueError("shape/text bounds must remain inside their frame")
            props = args.get("props", {})
            if not isinstance(props, dict) or set(props) - (
                {"fill", "fontSize", "textAutoResize"} if kind == "text" else {"fill"}
            ):
                raise ValueError("only solid fill and fixed default-font text properties are admitted")
            if not isinstance(props.get("fill", "#FFFFFF"), str) or not _HEX.fullmatch(props.get("fill", "#FFFFFF")):
                raise ValueError("fill must be a literal RGB/RGBA hex color")
            if kind == "text":
                text(args.get("text"), 256)
                integer(props.get("fontSize", 12), 6, 64)
                if props.get("textAutoResize", "none") != "none":
                    raise ValueError("only fixed-size text is admitted")
                # v0.10 node.create auto-sizes text before applying props.
                # Its geometry-first props pass must receive the same validated
                # box so the requested fixed height is not lost to that step.
                args["props"] = dict(
                    props,
                    width=args["width"],
                    height=args["height"],
                    textAutoResize="none",
                    fontFamily="Inter",
                    fontStyle="Regular",
                )
            elif "text" in args:
                raise ValueError("text payload belongs only to text layers")
            return args, None
        logical = logical_name(args.get("path"))
        if name == "open_file":
            if self._modified or self._opened or logical not in self.staged:
                raise ValueError("open requires a fresh untouched session and an explicitly admitted native snapshot")
            staged = self.staged[logical]
            raw = self.workspace.read(staged["path"].name, MAX_PROJECT_BYTES)
            if hashlib.sha256(raw).hexdigest() != staged["sha256"]:
                raise ValueError("admitted native snapshot changed before opening")
            inspect_project(raw)
            return {"path": str(staged["path"])}, ("open", logical)
        if os.path.lexists(self.workspace.path(logical)) or os.path.lexists(self.workspace.root / logical):
            raise FileExistsError("native saves/exports never overwrite existing artifacts")
        args["path"] = str(self.workspace.path(logical))
        if name == "save_file":
            if Path(logical).suffix != ".figcraft":
                raise ValueError("save requires a new native .figcraft basename")
            return args, ("project", logical)
        fmt = args.get("format", Path(logical).suffix[1:])
        if fmt not in {"svg", "png", "pdf"} or Path(logical).suffix != "." + fmt:
            raise ValueError("export requires a matching PNG/SVG/PDF basename and format")
        ids = args.get("ids")
        if not isinstance(ids, list) or len(ids) != 1 or type(ids[0]) is not int:
            raise ValueError("export selects exactly one owned frame")
        frame = self._nodes.get(ids[0])
        if not frame or frame["type"] != "frame":
            raise ValueError("export target must be this session's owned frame")
        scale = args.get("scale", 1)
        number(scale, 0.25, 2)
        if type(args.get("contentsOnly", True)) is not bool or args.get("contentsOnly", True) is not True:
            raise ValueError("export includes only the selected frame")
        if args.get("includeBoundingBox", True) is not True or type(args.get("includeBoundingBox", True)) is not bool:
            raise ValueError("export uses the selected frame's explicit bounds")
        if fmt == "svg":
            if args.get("svgOutlineText", False) is not False:
                raise ValueError("SVG keeps text as editable text elements in this profile")
            args["svgOutlineText"] = False
        elif "svgOutlineText" in args:
            raise ValueError("SVG options cannot be applied to another format")
        args.update(format=fmt, scale=scale, contentsOnly=True, includeBoundingBox=True)
        return args, (fmt, logical)

    def call(self, name, arguments=None):
        with self._lock:
            args, output = self._prepare(name, {} if arguments is None else arguments)
            if name == "create_node":
                self._attempts += 1
            if name not in {"inspect_document", "get_node"}:
                self._modified = True
            native = self.client.call(name, args)
            completed = not native.get("isError", False)
            result = {
                "ok": completed,
                "outcome": "completed" if completed else "native_error",
                "native": native,
                "artifacts": [],
            }
            if not completed:
                if name not in {"inspect_document", "get_node"}:
                    self.client.invalidate("completed mutating native error may follow partial work")
                return result
            try:
                if name == "create_node":
                    value = native_json(native)
                    identifier = integer(value.get("id"), 1, 100000)
                    node = value.get("node", {})
                    if (
                        identifier in self._nodes
                        or node.get("id") != identifier
                        or node.get("type", "").lower() != args["type"]
                    ):
                        raise ValueError("created layer identity/type readback differs")
                    if any(node.get(key) != args[key] for key in ("x", "y", "width", "height")):
                        raise ValueError("created layer geometry readback differs")
                    if args["type"] == "text" and node.get("characters") != args["text"]:
                        raise ValueError("created text readback differs")
                    self._nodes[identifier] = {"type": args["type"], "width": args["width"], "height": args["height"]}
                elif output is not None:
                    kind, logical = output
                    if kind == "open":
                        value = native_json(native)
                        opened = value.get("opened", {})
                        if opened.get("warnings") or opened.get("repairs"):
                            raise ValueError("native open reported repairs or warnings")
                        profile = self.staged[logical]["profile"]
                        outline = value.get("document", {})
                        pages = outline.get("pages", [])
                        if (
                            outline.get("currentPage") != profile["page_id"]
                            or len(pages) != 1
                            or pages[0].get("id") != profile["page_id"]
                            or pages[0].get("type", "").lower() != "page"
                        ):
                            raise ValueError("native open page readback differs from the admitted snapshot")
                        frames = {node["id"]: node for node in pages[0].get("children", [])}
                        expected = {key: node for key, node in profile["nodes"].items() if node["type"] == "frame"}
                        if set(frames) != set(expected) or any(
                            frames[key].get("type", "").lower() != "frame"
                            or any(frames[key].get(field) != node[field] for field in ("x", "y", "width", "height"))
                            for key, node in expected.items()
                        ):
                            raise ValueError("native open frame readback differs from the admitted snapshot")
                        self._nodes = copy.deepcopy(profile["nodes"])
                        self._opened = True
                    else:
                        data = self.workspace.read(
                            logical, MAX_PROJECT_BYTES if kind == "project" else 16 * 1024 * 1024
                        )
                        if kind == "project":
                            profile = inspect_project(data)
                            result["project_profile"] = {
                                key: value for key, value in profile.items() if key not in {"document", "nodes"}
                            }
                            # Core's Python/Rust JSON bridge requires object
                            # keys to be strings. Internal owned ids stay ints.
                            result["project_profile"]["nodes"] = {
                                str(identifier): node for identifier, node in profile["nodes"].items()
                            }
                        elif kind == "png":
                            result["format_profile"] = inspect_png(data)
                        elif kind == "svg":
                            result["format_profile"] = inspect_svg(data)
                        elif not data.startswith(b"%PDF-"):
                            raise ValueError("native PDF header is invalid")
                        result["artifacts"] = [self.workspace.publish_snapshot(logical, data)]
            except BaseException as exc:
                self.client.invalidate("complete native result failed postcondition/admission/publication")
                result.update(
                    ok=False,
                    outcome="indeterminate",
                    postcondition_error={"type": type(exc).__name__, "message": str(exc)[:2000]},
                )
            return result

    def close(self):
        with self._lock:
            self.client.close()
