"""Negative probes for independent acceptance readers; no vendor executes."""

import io

import pytest
from design_oracle import TITLE, inspect_pdf, inspect_png, inspect_svg


def image_bytes(*, altered=False):
    image_module = pytest.importorskip("PIL.Image")
    draw_module = pytest.importorskip("PIL.ImageDraw")
    image = image_module.new("RGBA", (256, 160), "white")
    draw = draw_module.Draw(image)
    draw.rectangle((16, 16, 95, 79), fill="#204080")
    draw.rectangle((144, 24, 223, 103), fill="#e08020")
    draw.rectangle((20, 124, 50, 130), fill="#202020")
    if altered:
        image.putpixel((40, 40), (255, 0, 0, 255))
    stream = io.BytesIO()
    image.save(stream, format="PNG")
    return stream.getvalue()


def test_independent_png_oracle_checks_interiors_and_every_reopened_pixel(tmp_path):
    first, reopened = tmp_path / "first.png", tmp_path / "reopened.png"
    first.write_bytes(image_bytes())
    reopened.write_bytes(image_bytes())
    result = inspect_png(reopened, first)
    assert result["max_solid_channel_error"] == 0 and result["full_reopen_pixel_equality"]
    assert result["solid_pixels_checked"] > 30000
    reopened.write_bytes(image_bytes(altered=True))
    with pytest.raises(ValueError, match="calibration color"):
        inspect_png(reopened, first)


def svg(*, shift=0, title=TITLE):
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 160">'
        f'<path transform="matrix(1 0 0 1 {16 + shift} 16)" d="M0 0L80 0L80 64L0 64Z" fill="#204080"/>'
        f'<path transform="matrix(1 0 0 1 144 24)" d="M0 0L80 0L80 80L0 80Z" fill="#e08020"/>'
        f'<text transform="matrix(1 0 0 1 16 120)"><tspan>{title}</tspan></text></svg>'
    ).encode()


def test_svg_geometry_and_literal_text_are_verified_separately(tmp_path):
    path = tmp_path / "sample.svg"
    path.write_bytes(svg())
    assert inspect_svg(path)["texts"] == [TITLE]
    path.write_bytes(svg(shift=1))
    with pytest.raises(ValueError, match="rectangle geometry"):
        inspect_svg(path)
    path.write_bytes(svg(title="different"))
    with pytest.raises(ValueError, match="editable text"):
        inspect_svg(path)


def pdf_bytes(title=TITLE, width=256):
    pypdf = pytest.importorskip("pypdf")
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    writer = pypdf.PdfWriter()
    page = writer.add_blank_page(width, 160)
    page[NameObject("/Resources")] = DictionaryObject(
        {
            NameObject("/Font"): DictionaryObject(
                {
                    NameObject("/F1"): DictionaryObject(
                        {
                            NameObject("/Type"): NameObject("/Font"),
                            NameObject("/Subtype"): NameObject("/Type1"),
                            NameObject("/BaseFont"): NameObject("/Helvetica"),
                        }
                    )
                }
            )
        }
    )
    stream = DecodedStreamObject()
    stream.set_data(f"BT /F1 16 Tf 16 24 Td ({title}) Tj ET".encode())
    page[NameObject("/Contents")] = stream
    target = io.BytesIO()
    writer.write(target)
    return target.getvalue()


def test_pdf_geometry_and_independent_text_extraction_fail_on_different_content(tmp_path):
    path = tmp_path / "sample.pdf"
    path.write_bytes(pdf_bytes())
    assert inspect_pdf(path)["text"] == TITLE
    path.write_bytes(pdf_bytes(title="different"))
    with pytest.raises(ValueError, match="text differs"):
        inspect_pdf(path)
    path.write_bytes(pdf_bytes(width=255))
    with pytest.raises(ValueError, match="MediaBox"):
        inspect_pdf(path)
