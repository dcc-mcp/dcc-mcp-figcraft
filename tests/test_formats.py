import struct
import zlib

import pytest

from dcc_mcp_figcraft.formats import inspect_png, inspect_svg


def chunk(kind, payload):
    return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF)


def image(*, width=2, height=2, raw=None, extra=b""):
    raw = raw if raw is not None else b"\0\xff\0\0\xff\xff\0\0\xff" * height
    header = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + extra + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")
    )


def test_complete_png_geometry_crc_and_bounded_scanlines_are_admitted():
    assert inspect_png(image()) == {"width": 2, "height": 2, "channels": 4, "bits": 8}


@pytest.mark.parametrize(
    "mutation", ["crc", "truncated", "trailing", "large", "short_scan", "large_scan", "filter", "animation"]
)
def test_png_rejects_crc_truncation_bombs_bad_filters_and_hidden_frames(mutation):
    raw = image()
    if mutation == "crc":
        raw = bytearray(raw)
        raw[-1] ^= 1
        raw = bytes(raw)
    elif mutation == "truncated":
        raw = raw[:-2]
    elif mutation == "trailing":
        raw += b"outside"
    elif mutation == "large":
        raw = image(width=1000000)
    elif mutation == "short_scan":
        raw = image(raw=b"\0")
    elif mutation == "large_scan":
        raw = image(raw=b"\0" * 1000000)
    elif mutation == "filter":
        raw = image(raw=b"\5" + b"\0" * 8 + b"\0" * 9)
    else:
        raw = image(extra=chunk(b"acTL", struct.pack(">II", 2, 0)))
    with pytest.raises(ValueError):
        inspect_png(raw)


def test_svg_accepts_authored_text_that_merely_looks_like_an_attribute():
    assert (
        inspect_svg(b'<svg xmlns="http://www.w3.org/2000/svg"><text>href= is plain text</text></svg>')["elements"] == 2
    )


@pytest.mark.parametrize(
    "body",
    [
        b"<script/>",
        b'<image href="http://outside.invalid/x"/>',
        b'<path onclick="run()"/>',
        b'<path fill="url(http://outside.invalid)"/>',
        b"<foreignObject/>",
    ],
)
def test_svg_rejects_active_content_and_external_references(body):
    with pytest.raises(ValueError):
        inspect_svg(b'<svg xmlns="http://www.w3.org/2000/svg">' + body + b"</svg>")


def test_svg_accepts_only_local_clip_references_and_refuses_document_entities():
    inspect_svg(
        b'<svg><defs><clipPath id="clip-1"><rect width="2" height="2"/></clipPath></defs>'
        b'<g clip-path="url(#clip-1)"/></svg>'
    )
    with pytest.raises(ValueError):
        inspect_svg(b'<!DOCTYPE svg [<!ENTITY data "expanded">]><svg/>')


@pytest.mark.parametrize("encoding", ["utf-16", "utf-16-le", "utf-16-be"])
def test_svg_encoded_document_declarations_cannot_bypass_admission(encoding):
    raw = '<!DOCTYPE svg [<!ENTITY x "expanded">]><svg><text>&x;</text></svg>'.encode(encoding)
    with pytest.raises(ValueError):
        inspect_svg(raw)


@pytest.mark.parametrize(
    "payload",
    [
        rb'<svg><rect style="fill:u\72l(https://outside.invalid/x)"/></svg>',
        b'<svg><rect style="fill:red"/></svg>',
        b'<svg><rect unknown="payload"/></svg>',
    ],
)
def test_svg_css_escapes_generic_style_and_unknown_attributes_are_rejected(payload):
    with pytest.raises(ValueError):
        inspect_svg(payload)
    assert inspect_svg(b'<svg><g style="isolation:isolate"><path d="M0 0L1 1Z"/></g></svg>')["elements"] == 3
