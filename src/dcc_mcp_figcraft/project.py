"""Bounded static native FigCraft ZIP profile; never a general .fig importer."""

from __future__ import annotations

import io
import json
import math
import stat
import zipfile

from .formats import inspect_png

MAX_PROJECT_BYTES = 8 * 1024 * 1024
MAX_JSON_BYTES = 1024 * 1024
MAX_NODES = 33  # one page and at most32 authored layers
MAX_SIDE = 1024


def require(condition, message):
    if not condition:
        raise ValueError(message)


def number(value, minimum=0, maximum=MAX_SIDE):
    require(
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and math.isfinite(value)
        and minimum <= value <= maximum,
        "a bounded finite number is required",
    )
    return value


def text(value, limit=128):
    require(
        isinstance(value, str)
        and len(value) <= limit
        and all(32 <= ord(char) <= 126 or char == "\n" for char in value),
        "bounded authored ASCII text is required",
    )
    return value


def closed(value, keys, label):
    require(isinstance(value, dict) and not set(value) - set(keys), "unreviewed " + label + " fields")


def color(value):
    closed(value, {"r", "g", "b", "a"}, "color")
    require({"r", "g", "b"} <= set(value), "complete RGB color required")
    for channel in value.values():
        number(channel, 0, 1)


def fills(value):
    require(isinstance(value, list) and len(value) <= 1, "at most one solid fill is admitted")
    for paint in value:
        closed(paint, {"type", "color", "opacity", "visible", "blend"}, "paint")
        require(paint.get("type") == "solid", "images, gradients and patterns are outside this static profile")
        color(paint.get("color"))
        number(paint.get("opacity", 1), 0, 1)
        require(
            type(paint.get("visible", True)) is bool and paint.get("blend", "normal") == "normal",
            "plain solid fill required",
        )


def text_style(value):
    closed(
        value,
        {
            "font_family",
            "font_style",
            "font_size",
            "line_height",
            "letter_spacing",
            "decoration",
            "decoration_look",
            "case",
            "fills",
            "link",
            "variations",
            "style_id",
        },
        "text style",
    )
    require(
        value.get("font_family", "Inter") == "Inter" and value.get("font_style", "Regular") == "Regular",
        "built-in Inter Regular only",
    )
    number(value.get("font_size", 12), 6, 64)
    require(value.get("line_height", {"unit": "auto"}) == {"unit": "auto"}, "default line height only")
    spacing = value.get("letter_spacing", {"unit": "percent", "value": 0})
    require(
        spacing == {"unit": "percent", "value": 0} and type(spacing["value"]) in {int, float},
        "default letter spacing only",
    )
    require(
        value.get("decoration", "none") == "none" and value.get("case", "original") == "original",
        "plain original text only",
    )
    require(
        value.get("decoration_look") is None
        and value.get("fills") is None
        and value.get("link") is None
        and type(value.get("variations", {})) is dict
        and not value.get("variations", {})
        and value.get("style_id") is None,
        "linked/styled/external text data is not admitted",
    )


def child_layout(value):
    defaults = {
        "sizing_h": "fixed",
        "sizing_v": "fixed",
        "absolute": False,
        "min_w": None,
        "max_w": None,
        "min_h": None,
        "max_h": None,
        "grid_column": None,
        "grid_row": None,
        "grid_column_span": 0,
        "grid_row_span": 0,
        "grid_align_h": None,
        "grid_align_v": None,
    }
    closed(value, defaults, "child layout")
    require(
        all(type(item) is type(defaults[key]) and item == defaults[key] for key, item in value.items()),
        "only default fixed child layout is admitted",
    )


def validate_document(document):
    """Validate the persisted source schema and a complete simple scene graph."""
    closed(
        document,
        {
            "format",
            "version",
            "imageIndex",
            "name",
            "pages",
            "nodes",
            "next_id",
            "styles",
            "variables",
            "current_page",
            "document_colors",
            "comments",
            "color_profile",
            "image_presets",
            "annotation_categories",
            "dev_snapshots",
        },
        "native document",
    )
    require(
        document.get("format") == "figcraft" and type(document.get("version")) is int and document["version"] == 1,
        "native FigCraft format/version1 required",
    )
    text(document.get("name"))
    for key in ("imageIndex", "styles", "document_colors", "comments", "image_presets"):
        require(document.get(key, []) == [], "this static profile has no " + key)
    require(
        document.get("variables", {"collections": [], "variables": []}) == {"collections": [], "variables": []},
        "variables are outside this profile",
    )
    require(
        document.get("annotation_categories") is None
        and type(document.get("dev_snapshots", {})) is dict
        and not document.get("dev_snapshots", {}),
        "annotations/snapshots are outside this profile",
    )
    require(document.get("color_profile", "srgb") == "srgb", "this first profile admits sRGB only")
    nodes = document.get("nodes")
    require(isinstance(nodes, dict) and 1 <= len(nodes) <= MAX_NODES, "bounded complete native node map required")
    ids = set()
    for key, node in nodes.items():
        require(
            isinstance(key, str) and key.isdecimal() and 0 < int(key) <= 100000,
            "plain small integer node keys required",
        )
        require(
            isinstance(node, dict) and type(node.get("id")) is int and key == str(node["id"]), "node key and id differ"
        )
        ids.add(int(key))
    pages = document.get("pages")
    require(
        isinstance(pages, list) and len(pages) == 1 and type(pages[0]) is int and pages[0] in ids,
        "one native page required",
    )
    require(type(document.get("current_page")) is int and document["current_page"] == pages[0], "current page differs")
    require(
        type(document.get("next_id")) is int and max(ids) < document["next_id"] <= 100001,
        "bounded fresh next_id required",
    )
    common = {
        "id",
        "name",
        "type",
        "parent",
        "children",
        "visible",
        "locked",
        "opacity",
        "blend",
        "transform",
        "width",
        "height",
        "fills",
        "strokes",
        "clip",
        "child_layout",
    }
    result = {}
    for key, node in nodes.items():
        kind = node.get("type")
        extra = (
            {"background", "flows", "prototype", "guides"}
            if kind == "page"
            else ({"characters", "style", "auto_resize"} if kind == "text" else set())
        )
        closed(node, common | extra, "native node")
        require(kind in {"page", "frame", "rectangle", "text"}, "unreviewed native node kind")
        text(node.get("name"))
        number(node.get("width"), 0 if kind == "page" else 1)
        number(node.get("height"), 0 if kind == "page" else 1)
        transform = node.get("transform", [1, 0, 0, 1, 0, 0])
        require(
            isinstance(transform, list) and len(transform) == 6 and transform[:4] == [1, 0, 0, 1],
            "translation-only native geometry required",
        )
        for value in transform:
            number(value)
        require(
            type(node.get("visible", True)) is bool and type(node.get("locked", False)) is bool,
            "boolean native visibility/lock required",
        )
        number(node.get("opacity", 1), 0, 1)
        require(type(node.get("clip", False)) is bool, "boolean clip required")
        require(node.get("blend", "passThrough") in {"normal", "passThrough"}, "plain blend only")
        fills(node.get("fills", []))
        require(node.get("strokes", []) == [], "strokes are outside this initial geometry profile")
        if "child_layout" in node:
            child_layout(node["child_layout"])
        children = node.get("children", [])
        require(isinstance(children, list) and len(children) <= 32, "bounded child references required")
        require(all(type(child) is int and child in ids for child in children), "unknown child reference")
        require(len(set(children)) == len(children), "unique child references required")
        if kind == "page":
            require(int(key) == pages[0] and node.get("parent") is None, "page graph differs")
            color(node.get("background"))
            require(
                node.get("flows", []) == [] and node.get("guides", []) == [], "flows/guides are outside this profile"
            )
            prototype = node.get("prototype", {})
            closed(prototype, {"device", "background", "rotation"}, "page prototype defaults")
            require(
                prototype.get("device", "None") == "None" and prototype.get("rotation", "portrait") == "portrait",
                "prototype activation is outside this profile",
            )
            if "background" in prototype:
                color(prototype["background"])
        else:
            require(
                type(node.get("parent")) is int and node["parent"] in ids, "non-page node must have an owned parent"
            )
            parent = nodes[str(node["parent"])]
            require(
                (kind == "frame" and parent.get("type") == "page")
                or (kind in {"rectangle", "text"} and parent.get("type") == "frame"),
                "single-level frames with owned shape/text children only",
            )
            require(int(key) in parent.get("children", []), "native parent/child reference mismatch")
            if kind != "frame":
                require(not children, "leaf nodes cannot have children")
                require(
                    transform[4] + node["width"] <= parent["width"]
                    and transform[5] + node["height"] <= parent["height"],
                    "children must fit inside their frame",
                )
            else:
                require(node.get("clip", False) is True, "bounded frames must clip their contents")
        for child in children:
            require(nodes[str(child)].get("parent") == int(key), "native child/parent reference mismatch")
        if kind == "text":
            text(node.get("characters"), 256)
            require(node.get("auto_resize") == "none", "fixed-size text required")
            text_style(node.get("style", {}))
        result[int(key)] = {
            "type": kind,
            "width": node["width"],
            "height": node["height"],
            "x": transform[4],
            "y": transform[5],
            "parent": node.get("parent"),
            "name": node["name"],
        }
    require({node["type"] for node in result.values()} >= {"page"}, "page is missing")
    return {"format": "figcraft", "version": 1, "page_id": pages[0], "nodes": result, "document": document}


def _unique(pairs):
    value = {}
    for key, item in pairs:
        require(key not in value, "duplicate native JSON key")
        value[key] = item
    return value


def inspect_project(data):
    """Read only two known ZIP members; reject aliases, links and hidden state."""
    require(isinstance(data, bytes) and 0 < len(data) <= MAX_PROJECT_BYTES, "bounded native .figcraft ZIP required")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        members = archive.infolist()
        names = [member.filename for member in members]
        require(
            len(names) == len(set(names))
            and set(names) <= {"document.json", "thumbnail.png"}
            and "document.json" in names,
            "only document.json and optional thumbnail.png are admitted",
        )
        for member in members:
            mode = member.external_attr >> 16
            require(
                not member.is_dir() and stat.S_IFMT(mode) in {0, stat.S_IFREG} and not member.flag_bits & 1,
                "ZIP special files, directories, links and encryption are not admitted",
            )
            require(
                member.compress_type in {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED}, "unsupported native ZIP compression"
            )
            limit = MAX_JSON_BYTES if member.filename == "document.json" else 4 * 1024 * 1024
            require(0 < member.file_size <= limit, "native ZIP member exceeds this profile")
        document_raw = archive.read("document.json")
        require(len(document_raw) <= MAX_JSON_BYTES, "native JSON exceeds this profile")
        document = json.loads(
            document_raw, object_pairs_hook=_unique, parse_constant=lambda _: require(False, "nonfinite JSON")
        )
        profile = validate_document(document)
        if "thumbnail.png" in names:
            thumbnail = archive.read("thumbnail.png")
            inspect_png(thumbnail, max_side=1024)
    return profile


def admitted_snapshot(data):
    """Repack only validated document data, avoiding alternate ZIP interpretations.

    The original native file is retained separately. The fresh process opens
    this canonical data-only snapshot; source ZIP byte identity is not claimed.
    Thumbnails, history and assets are never forwarded as an input side channel.
    """
    profile = inspect_project(data)
    raw = json.dumps(profile["document"], sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        member = zipfile.ZipInfo("document.json", date_time=(1980, 1, 1, 0, 0, 0))
        member.compress_type = zipfile.ZIP_DEFLATED
        member.external_attr = (stat.S_IFREG | 0o600) << 16
        archive.writestr(member, raw)
    return output.getvalue(), profile
