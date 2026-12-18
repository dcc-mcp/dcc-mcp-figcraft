import copy
import io
import json
import stat
import zipfile

import pytest

from dcc_mcp_figcraft.project import admitted_snapshot, inspect_project, validate_document


def static_document():
    return {
        "format": "figcraft",
        "version": 1,
        "imageIndex": [],
        "name": "Original Orbit Card",
        "pages": [1],
        "next_id": 5,
        "current_page": 1,
        "styles": [],
        "variables": {"collections": [], "variables": []},
        "comments": [],
        "document_colors": [],
        "nodes": {
            "1": {
                "id": 1,
                "name": "Page 1",
                "type": "page",
                "width": 0,
                "height": 0,
                "children": [2],
                "background": {"r": 1, "g": 1, "b": 1, "a": 1},
                "flows": [],
                "prototype": {"device": "None", "rotation": "portrait"},
                "guides": [],
            },
            "2": {
                "id": 2,
                "name": "Orbit Card",
                "type": "frame",
                "width": 256,
                "height": 160,
                "parent": 1,
                "children": [3, 4],
                "clip": True,
                "fills": [{"type": "solid", "color": {"r": 1, "g": 1, "b": 1, "a": 1}}],
            },
            "3": {
                "id": 3,
                "name": "Blue panel",
                "type": "rectangle",
                "width": 80,
                "height": 64,
                "parent": 2,
                "transform": [1, 0, 0, 1, 16, 16],
                "blend": "normal",
                "fills": [{"type": "solid", "color": {"r": 0, "g": 0.25, "b": 1, "a": 1}}],
            },
            "4": {
                "id": 4,
                "name": "Original title",
                "type": "text",
                "width": 208,
                "height": 32,
                "parent": 2,
                "transform": [1, 0, 0, 1, 16, 112],
                "blend": "normal",
                "characters": "ORBIT / 01",
                "style": {"font_family": "Inter", "font_style": "Regular", "font_size": 20},
                "auto_resize": "none",
            },
        },
    }


def archive_bytes(document=None, *, entries=None):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("document.json", json.dumps(document or static_document(), allow_nan=True))
        for name, data in entries or []:
            archive.writestr(name, data)
    return stream.getvalue()


def test_original_native_static_scene_validates_and_canonicalizes_deterministically():
    raw = archive_bytes()
    first, profile = admitted_snapshot(raw)
    second, again = admitted_snapshot(first)
    assert first == second and profile == again
    assert inspect_project(first)["nodes"][4]["type"] == "text"
    with zipfile.ZipFile(io.BytesIO(first)) as archive:
        assert archive.namelist() == ["document.json"]
    assert profile["document"]["nodes"]["4"]["characters"] == "ORBIT / 01"


def test_actual_upstream_serde_text_spacing_tags_are_accepted_without_admitting_variants():
    document = static_document()
    style = document["nodes"]["4"]["style"]
    style.update(line_height={"unit": "auto"}, letter_spacing={"unit": "percent", "value": 0})
    assert validate_document(document)["nodes"][4]["type"] == "text"
    style["line_height"] = {"unit": "pixels", "value": 500}
    with pytest.raises(ValueError, match="line height"):
        validate_document(document)


@pytest.mark.parametrize(
    "key,value", [("libraries", {}), ("unknown", None), ("comments", [{}]), ("imageIndex", [{}]), ("styles", [{}])]
)
def test_native_document_rejects_hidden_or_unreviewed_root_state(key, value):
    model = static_document()
    model[key] = value
    with pytest.raises(ValueError):
        validate_document(model)


@pytest.mark.parametrize(
    "key,value", [("interactions", []), ("plugin_data", {}), ("dev_resources", []), ("exports", []), ("effects", [])]
)
def test_static_node_profile_is_closed_even_for_unsupported_empty_fields(key, value):
    model = static_document()
    model["nodes"]["3"][key] = value
    with pytest.raises(ValueError):
        validate_document(model)


@pytest.mark.parametrize("kind", ["image", "gradient", "pattern"])
def test_non_solid_paint_is_never_forwarded_to_native(kind):
    model = static_document()
    model["nodes"]["3"]["fills"] = [
        {"type": kind, "color": {"r": 0, "g": 0, "b": 0}, "image": "http://outside.invalid/file"}
    ]
    with pytest.raises(ValueError):
        inspect_project(archive_bytes(model))


@pytest.mark.parametrize(
    "key,value",
    [
        ("link", "https://outside.invalid"),
        ("style_id", "foreign"),
        ("font_family", "External"),
        ("variations", {"wght": 600}),
        ("unknown", 1),
    ],
)
def test_linked_and_rich_text_are_rejected(key, value):
    model = static_document()
    model["nodes"]["4"]["style"][key] = value
    with pytest.raises(ValueError):
        validate_document(model)


@pytest.mark.parametrize(
    "mutation",
    [
        "orphan",
        "cycle",
        "duplicate",
        "bad_id",
        "id_alias",
        "unknown_ref",
        "second_page",
        "child_outside",
        "affine_scale",
        "nonfinite",
        "bool_id",
    ],
)
def test_complete_native_graph_and_geometry_refuse_corrupt_or_unbounded_inputs(mutation):
    model = static_document()
    if mutation == "orphan":
        model["nodes"]["2"]["children"].pop()
    elif mutation == "cycle":
        model["nodes"]["2"]["parent"] = 2
    elif mutation == "duplicate":
        model["nodes"]["2"]["children"].append(3)
    elif mutation == "bad_id":
        model["nodes"]["3"]["id"] = 7
    elif mutation == "id_alias":
        model["nodes"]["03"] = model["nodes"].pop("3")
    elif mutation == "unknown_ref":
        model["nodes"]["2"]["children"].append(700)
    elif mutation == "second_page":
        model["pages"].append(2)
    elif mutation == "child_outside":
        model["nodes"]["3"]["width"] = 500
    elif mutation == "affine_scale":
        model["nodes"]["3"]["transform"][0] = 5
    elif mutation == "nonfinite":
        model["nodes"]["3"]["width"] = float("nan")
    else:
        model["nodes"]["2"]["children"][0] = True
    with pytest.raises((ValueError, KeyError)):
        inspect_project(archive_bytes(model))


@pytest.mark.parametrize(
    "entry",
    ["../outside", "images/foreign", "versions/index.json", "branches/b/head.json", "library/index.json", "unreviewed"],
)
def test_native_zip_rejects_hidden_assets_versions_paths_or_unknown_members(entry):
    with pytest.raises(ValueError):
        inspect_project(archive_bytes(entries=[(entry, b"unsafe entry")]))


def test_native_zip_refuses_duplicate_member_and_symlink():
    with pytest.warns(UserWarning, match="Duplicate"):
        duplicate = archive_bytes(entries=[("document.json", b"{}")])
    with pytest.raises(ValueError):
        inspect_project(duplicate)
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        link = zipfile.ZipInfo("document.json")
        link.external_attr = (stat.S_IFLNK | 0o700) << 16
        archive.writestr(link, "/outside/file")
    with pytest.raises(ValueError, match="special"):
        inspect_project(stream.getvalue())


def test_native_json_refuses_duplicate_keys_before_data_is_repacked():
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr("document.json", '{"format":"figcraft","format":"external"}')
    with pytest.raises(ValueError, match="duplicate"):
        inspect_project(stream.getvalue())


def test_native_thumbnail_must_be_bounded_png_and_is_not_forwarded():
    with pytest.raises(ValueError, match="PNG"):
        inspect_project(archive_bytes(entries=[("thumbnail.png", b"not-a-thumbnail")]))
    model = copy.deepcopy(static_document())
    assert validate_document(model)["page_id"] == 1


@pytest.mark.parametrize(
    "field,value", [("current_page", True), ("dev_snapshots", False), ("dev_snapshots", []), ("dev_snapshots", None)]
)
def test_native_default_containers_and_page_identity_keep_exact_serde_types(field, value):
    document = static_document()
    document[field] = value
    with pytest.raises(ValueError):
        validate_document(document)


@pytest.mark.parametrize("field,value", [("grid_column_span", False), ("sizing_h", 0), ("absolute", 0)])
def test_native_child_layout_defaults_do_not_accept_boolean_number_aliases(field, value):
    document = static_document()
    document["nodes"]["4"]["child_layout"] = {field: value}
    with pytest.raises(ValueError):
        validate_document(document)


@pytest.mark.parametrize(
    "field,value", [("variations", []), ("variations", None), ("letter_spacing", {"unit": "percent", "value": False})]
)
def test_text_default_maps_and_spacing_numbers_keep_exact_types(field, value):
    document = static_document()
    document["nodes"]["4"]["style"][field] = value
    with pytest.raises(ValueError):
        validate_document(document)
