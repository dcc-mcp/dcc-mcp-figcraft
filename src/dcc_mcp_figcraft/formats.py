"""Bounded generated-file admission, separate from independent visual oracles."""

from __future__ import annotations

import re
import struct
import xml.etree.ElementTree as ET
import zlib


def inspect_png(data, max_side=2048):
    if not isinstance(data, bytes) or not 33 <= len(data) <= 16 * 1024 * 1024 or data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("bounded PNG required")
    offset, header, compressed, ended, after_idat = 8, None, bytearray(), False, False
    allowed = {b"IHDR", b"IDAT", b"IEND", b"sRGB", b"gAMA", b"cHRM", b"pHYs", b"iCCP", b"cICP", b"tEXt", b"iTXt"}
    for _ in range(1024):
        if offset + 12 > len(data):
            raise ValueError("truncated PNG chunk")
        size, kind = struct.unpack_from(">I4s", data, offset)
        start, end = offset + 8, offset + 8 + size
        if kind not in allowed or end + 4 > len(data):
            raise ValueError("unreviewed or truncated PNG chunk")
        payload = data[start:end]
        if zlib.crc32(kind + payload) & 0xFFFFFFFF != struct.unpack_from(">I", data, end)[0]:
            raise ValueError("PNG chunk checksum differs")
        if kind == b"IHDR":
            if offset != 8 or header is not None or size != 13:
                raise ValueError("one first PNG header required")
            width, height, bits, color, compression, filtering, interlace = struct.unpack(">IIBBBBB", payload)
            if not (
                0 < width <= max_side
                and 0 < height <= max_side
                and bits == 8
                and color in {2, 6}
                and compression == filtering == interlace == 0
            ):
                raise ValueError("bounded noninterlaced RGB/RGBA8 PNG required")
            header = (width, height, 3 if color == 2 else 4)
        elif header is None:
            raise ValueError("PNG header missing")
        elif kind == b"IDAT":
            if after_idat:
                raise ValueError("PNG image data must be contiguous")
            compressed.extend(payload)
        elif kind == b"IEND":
            if size or not compressed or end + 4 != len(data):
                raise ValueError("complete terminal PNG end required")
            ended = True
            break
        elif compressed:
            after_idat = True
        offset = end + 4
    if not ended or header is None:
        raise ValueError("incomplete PNG")
    width, height, channels = header
    stride = width * channels + 1
    expected = stride * height
    decoder = zlib.decompressobj()
    raw = decoder.decompress(bytes(compressed), expected + 1)
    if len(raw) != expected or not decoder.eof or decoder.unused_data or decoder.unconsumed_tail:
        raise ValueError("PNG expanded data differs from bounded scanline geometry")
    if any(raw[row * stride] > 4 for row in range(height)):
        raise ValueError("invalid PNG scanline filter")
    return {"width": width, "height": height, "channels": channels, "bits": 8}


def inspect_svg(data):
    if not isinstance(data, bytes) or not 0 < len(data) <= 8 * 1024 * 1024:
        raise ValueError("bounded SVG required")
    # The official exporter writes UTF-8. Do not let ElementTree auto-detect
    # UTF-16 and bypass the declaration/entity scan through embedded NULs.
    decoded = data.decode("utf-8-sig")
    lowered = decoded.lower()
    if "\x00" in decoded or "<!doctype" in lowered or "<!entity" in lowered:
        raise ValueError("SVG document types/entities are not admitted")
    root = ET.fromstring(decoded)
    allowed = {"svg", "g", "defs", "clipPath", "rect", "path", "text", "tspan", "title", "desc"}
    nodes = list(root.iter())
    attributes = {
        "id",
        "transform",
        "d",
        "fill",
        "fill-opacity",
        "fill-rule",
        "clip-path",
        "clip-rule",
        "width",
        "height",
        "viewBox",
        "x",
        "y",
        "rx",
        "ry",
        "opacity",
        "style",
        "font-family",
        "font-size",
        "font-weight",
        "font-style",
        "letter-spacing",
        "space",
    }
    if root.tag.rsplit("}", 1)[-1] != "svg" or len(nodes) > 8192:
        raise ValueError("bounded SVG scene required")
    for node in nodes:
        if node.tag.rsplit("}", 1)[-1] not in allowed or len(node.attrib) > 32:
            raise ValueError("unreviewed SVG element")
        for name, value in node.attrib.items():
            local = name.rsplit("}", 1)[-1]
            if local not in attributes or len(value) > 65536 or "\\" in value:
                raise ValueError("SVG event/external reference is not admitted")
            if local == "style" and value != "isolation:isolate":
                raise ValueError("only the official static isolation style is admitted")
            if "url(" in value.lower() and not re.fullmatch(r"url\(#[A-Za-z_][A-Za-z0-9_.:-]*\)", value):
                raise ValueError("SVG paint reference must be local")
    return {"elements": len(nodes)}
