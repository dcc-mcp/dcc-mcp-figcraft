"""Independent acceptance readers for the original Orbit static design.

This module never imports adapter validators, never writes an export and never
changes its tolerances after seeing native output. Pillow and pypdf are optional
qualification dependencies rather than runtime dependencies of the adapter.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

WIDTH, HEIGHT = 256, 160
TITLE = "ORBIT / 01"
COLOR_TOLERANCE = 1  # one 8-bit channel step, only for solid interior samples
GEOMETRY_TOLERANCE = 1e-6
LAYERS = {
    "Orbit Card": ("frame", 32, 48, 256, 160, "#ffffff"),
    "Blue panel": ("rectangle", 16, 16, 80, 64, "#204080"),
    "Orange panel": ("rectangle", 144, 24, 80, 80, "#e08020"),
    "Original title": ("text", 16, 120, 224, 24, "#202020"),
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def receipt(path):
    data = Path(path).read_bytes()
    return {"bytes": len(data), "sha256": digest(data)}


def inspect_native(path):
    """Independent JSON geometry/text/color reader, not the admission parser."""
    with zipfile.ZipFile(path) as archive:
        raw = archive.read("document.json")
    doc = json.loads(raw)
    require(doc["format"] == "figcraft" and doc["version"] == 1, "native format/version differs")
    nodes = list(doc["nodes"].values())
    require(len(nodes) == 5 and len(doc["pages"]) == 1, "exactly one page and four original layers required")
    model = {}
    for name, expected in LAYERS.items():
        selected = [node for node in nodes if node["name"] == name]
        require(len(selected) == 1, "one original named layer required: " + name)
        node = selected[0]
        kind, x, y, width, height, fill = expected
        transform = node.get("transform", [1, 0, 0, 1, 0, 0])
        require(transform == [1, 0, 0, 1, x, y], "native translation differs: " + name)
        require((node["type"], node["width"], node["height"]) == (kind, width, height), "native geometry differs")
        paint = node["fills"]
        require(len(paint) == 1 and paint[0]["type"] == "solid", "one solid native fill required")
        c = paint[0]["color"]
        actual = [c[key] for key in ("r", "g", "b")]
        wanted = [int(fill[i : i + 2], 16) / 255 for i in (1, 3, 5)]
        require(
            all(abs(a - b) <= GEOMETRY_TOLERANCE for a, b in zip(actual, wanted, strict=True)),
            "native RGB fill differs",
        )
        require(abs(c.get("a", 1) - 1) <= GEOMETRY_TOLERANCE, "native solid opacity differs")
        model[name] = {"id": node["id"], "geometry": list(expected[:5]), "fill": fill, "parent": node["parent"]}
        if kind == "text":
            require(node["characters"] == TITLE, "native original text differs")
            require(node["style"]["font_size"] == 16 and node["auto_resize"] == "none", "fixed text geometry differs")
            model[name]["text"] = node["characters"]
    frame_id = model["Orbit Card"]["id"]
    require(model["Orbit Card"]["parent"] == doc["pages"][0], "frame parent differs")
    require(all(model[name]["parent"] == frame_id for name in LAYERS if name != "Orbit Card"), "child parent differs")
    return {"layers": model, "document_json_sha256": digest(raw), **receipt(path)}


def inspect_png(path, reference=None):
    from PIL import Image

    with Image.open(path) as source:
        require(source.format == "PNG" and source.size == (WIDTH, HEIGHT), "PNG dimensions/format differ")
        image = source.convert("RGBA")
    pixels = image.tobytes()
    require(all(value == 255 for value in pixels[3::4]), "PNG must be fully opaque")
    tested, max_error = 0, 0
    for y in range(HEIGHT):
        for x in range(WIDTH):
            # Text is verified as ink and by SVG/PDF text readers separately.
            # One pixel around rectangle edges is excluded from color sampling.
            if 15 <= x <= 240 and 119 <= y <= 145:
                continue
            if any(
                a - 1 <= x <= a + w and b - 1 <= y <= b + h and not (a + 1 <= x < a + w - 1 and b + 1 <= y < b + h - 1)
                for a, b, w, h in ((16, 16, 80, 64), (144, 24, 80, 80))
            ):
                continue
            color = (255, 255, 255)
            if 16 <= x < 96 and 16 <= y < 80:
                color = (32, 64, 128)
            elif 144 <= x < 224 and 24 <= y < 104:
                color = (224, 128, 32)
            observed = image.getpixel((x, y))[:3]
            error = max(abs(a - b) for a, b in zip(observed, color, strict=True))
            max_error = max(error, max_error)
            require(error <= COLOR_TOLERANCE, "PNG solid calibration color differs")
            tested += 1
    ink = sum(image.getpixel((x, y))[:3] != (255, 255, 255) for y in range(120, 144) for x in range(16, 240))
    require(ink >= 30, "PNG original title must have visible ink")
    if reference is not None:
        with Image.open(reference) as first:
            require(
                first.size == image.size and first.convert("RGBA").tobytes() == pixels,
                "every original/reopened RGBA pixel must match exactly",
            )
    return {
        "width": WIDTH,
        "height": HEIGHT,
        "rgba_sha256": digest(pixels),
        "solid_pixels_checked": tested,
        "max_solid_channel_error": max_error,
        "tolerance": COLOR_TOLERANCE,
        "title_ink_pixels": ink,
        "full_reopen_pixel_equality": reference is not None,
        **receipt(path),
    }


def matrix(value):
    if value is None:
        return [1, 0, 0, 1, 0, 0]
    found = re.fullmatch(r"matrix\(([^)]+)\)", value)
    require(found is not None, "case expects an explicit SVG affine matrix")
    values = [float(v) for v in re.split(r"[ ,]+", found[1].strip())]
    require(len(values) == 6 and values[:4] == [1, 0, 0, 1], "SVG transform must be translation only")
    return values


def path_bounds(value, transform):
    tokens = re.findall(r"[A-Za-z]|[-+]?(?:\d*\.\d+|\d+)(?:[eE][-+]?\d+)?", value)
    points, pos = [], 0
    while pos < len(tokens):
        command = tokens[pos]
        pos += 1
        require(command in {"M", "L", "Z"}, "original rectangles require straight SVG paths")
        if command == "Z":
            continue
        require(pos + 1 < len(tokens), "SVG path point is incomplete")
        points.append((float(tokens[pos]) + transform[4], float(tokens[pos + 1]) + transform[5]))
        pos += 2
    require(len(points) >= 4, "SVG rectangle path is incomplete")
    return [
        min(p[0] for p in points),
        min(p[1] for p in points),
        max(p[0] for p in points) - min(p[0] for p in points),
        max(p[1] for p in points) - min(p[1] for p in points),
    ]


def inspect_svg(path):
    raw = Path(path).read_bytes()
    require(b"<!" not in raw, "declarations/entities are outside the oracle")
    root = ET.fromstring(raw)
    require([float(v) for v in root.attrib["viewBox"].split()] == [0, 0, WIDTH, HEIGHT], "SVG viewBox differs")
    paths, texts = {}, []

    def walk(node, offset=(0, 0)):
        transform = matrix(node.attrib.get("transform"))
        transform[4] += offset[0]
        transform[5] += offset[1]
        kind = node.tag.split("}")[-1]
        if kind == "path" and node.attrib.get("fill", "").lower() in {"#204080", "#e08020"}:
            fill = node.attrib["fill"].lower()
            require(fill not in paths, "one SVG calibration rectangle per color required")
            paths[fill] = path_bounds(node.attrib["d"], transform)
        elif kind == "text":
            texts.append("".join(node.itertext()))
        for child in node:
            walk(child, (transform[4], transform[5]))

    walk(root)
    for color, expected in (("#204080", [16, 16, 80, 64]), ("#e08020", [144, 24, 80, 80])):
        require(
            color in paths
            and all(abs(a - b) <= GEOMETRY_TOLERANCE for a, b in zip(paths[color], expected, strict=True)),
            "SVG calibration rectangle geometry differs",
        )
    require(texts == [TITLE], "SVG original editable text differs")
    return {"view_box": [0, 0, WIDTH, HEIGHT], "calibration_rectangles": paths, "texts": texts, **receipt(path)}


def inspect_pdf(path):
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(Path(path).read_bytes()), strict=True)
    require(not reader.is_encrypted and len(reader.pages) == 1, "one unencrypted PDF page required")
    page = reader.pages[0]
    media = [float(v) for v in page.mediabox]
    require(
        all(abs(a - b) <= GEOMETRY_TOLERANCE for a, b in zip(media, [0, 0, WIDTH, HEIGHT], strict=True)),
        "PDF MediaBox differs",
    )
    require(int(page.get("/Rotate", 0)) == 0 and float(page.get("/UserUnit", 1)) == 1, "PDF page units differ")
    require(not page.get("/Annots"), "PDF must contain no link/interaction annotations")
    title = " ".join(page.extract_text().split())
    require(title == TITLE, "PDF independently extracted original text differs")
    require(not page.images, "static vector PDF must contain no raster fallback images")
    return {"media_box": media, "text": title, "raster_images": 0, **receipt(path)}
