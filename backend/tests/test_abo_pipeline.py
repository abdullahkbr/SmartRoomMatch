"""ABO asset pipeline: classification, naming, optimisation and file checks."""

import io
import json
import struct

import pytest
from PIL import Image

from app.cv.glb_io import read_glb, write_glb
from app.data.furniture_types import TYPES
from scripts.abo_pipeline import (
    _brand_free_title,
    _check_glb,
    classify,
    display_name,
    optimise_glb,
)


@pytest.mark.parametrize("name, expected", [
    ("Amazon Brand – Rivet Sloane Mid-Century Modern Sofa with Tufted Back, 79.9\"W, Storm", "sofas"),
    ("Stone & Beam Andover Modern Right L-Sectional Sofa, 124\"W, Cream", "sectionals"),
    ("Rivet Modern Curved Back Accent Chair with Ottoman, Charcoal", "accent_chairs"),
    ("Rivet Damien Mid-Century Modern Channel-Backed Loveseat, 75\"W", "loveseats"),
    ("Rivet Mid-Century Two-Door Media Console Table, Espresso", "tv_stands"),
    ("Rivet Hairpin Console Table, White", "consoles"),
    ("Rivet Rachel Swivel Dining Room Kitchen Desk Chairs, 35\" Height", "office_chairs"),
    ("Stone & Beam Fisher Rustic Wood Nightstand, 22\"", "nightstands"),
    ("Movian Loue Sliding Door Wardrobe, 183 x 60 x 202cm", "wardrobes"),
    ("AmazonBasics Outdoor Patio Garden 3-pc Wicker Rattan Sectional Sofa Lounge Set", "outdoor_sofas"),
])
def test_classify_by_name(name, expected):
    assert classify(name) == expected


@pytest.mark.parametrize("name", [
    "Rivet Mid-Century Cone Nightstand Table Desk Lamp, Black",        # a lamp
    "Ravenna Home Pritchard Classic Recliner, Navy",                   # out of range
    "Stone & Beam Sofa Slipcover, Grey",                               # accessory
    "Rivet Kids Upholstered Bed, Pink",                                # children's
    "AmazonBasics Bat Shelter",                                        # not furniture
])
def test_out_of_scope_is_not_guessed(name):
    assert classify(name) is None


@pytest.mark.parametrize("name, expected", [
    ("Movian Hulio High Gloss 3 Drawer Dressing Table, Black and Walnut", "dressing_tables"),
    ("Stone & Beam Bridgewater Scalloped King Headboard, 88\"W", None),        # headboard only
    ("Rivet Velvet Queen Bed with Headboard, Steel Grey", "beds"),
    ("Stone & Beam Bagley Sectional Component, Right-Facing Corner Sofa", None),
    ("AmazonBasics Executive Sports Chair with Adjustable Height", None),       # gaming style
    ("Rivet Modern Round Pedestal Dining Table, Walnut", "dining_tables"),
])
def test_gap_categories(name, expected):
    assert classify(name) == expected


def test_selection_rotates_styles_and_defers_dated_ones():
    from scripts.abo_pipeline import _interleave_styles

    def c(i, style, score):
        return {"abo_id": i, "subcategory": "sofas", "style": style, "score": score}

    ordered = _interleave_styles([
        c("a", "Mid-century modern", 9), c("b", "Mid-century modern", 8),
        c("c", "Modern", 6), c("d", "Farmhouse", 7), c("e", "Contemporary", 5),
    ], min_score=0)
    ids = [x["abo_id"] for x in ordered]
    assert ids[:3] == ["a", "c", "e"]      # best of each current style first
    assert ids[-1] == "d"                  # dated style last despite its score


def test_light_grey_is_a_colour_not_a_lamp():
    assert classify("Stone & Beam Modern Sofa, 84\"W, Light Grey") == "sofas"


def test_names_drop_retailer_brand_and_line():
    title = _brand_free_title(
        "Amazon Brand – Rivet Sloane Mid-Century Modern Sofa with Tufted Back, 79.9\"W, Storm", "Rivet")
    assert title == "Sloane Mid-Century Modern Sofa with Tufted Back"
    assert display_name(title, "sofas") == "Mid-Century Modern Sofa With Tufted Back"


def test_names_pick_the_product_segment():
    title = _brand_free_title(
        "Amazon Brand - Alkove - Hayes - Modern Triangular Coffee Table with Shelf - Wild Oak", None)
    assert title == "Modern Triangular Coffee Table with Shelf"


def test_descriptive_first_word_is_kept():
    title = _brand_free_title("Amazon Brand - Movian Loue Sliding Door Wardrobe, 183 x 60cm", "Movian")
    assert display_name(title, "wardrobes") == "Sliding Door Wardrobe"


def test_new_types_are_declared():
    for sub in ("accent_chairs", "ottomans", "chest_of_drawers", "credenzas",
                "benches", "shoe_cabinets", "bar_stools"):
        assert sub in TYPES and TYPES[sub].subcategory == sub


def _png(size, colour, mode="RGB"):
    out = io.BytesIO()
    Image.new(mode, (size, size), colour).save(out, "PNG")
    return out.getvalue()


def _glb_with_textures(path, images):
    """A minimal GLB: one triangle and the given embedded images."""
    positions = struct.pack("<9f", 0, 0, 0, 1, 0, 0, 0, 1, 0)
    chunks = [positions] + images
    binary, views = b"", []
    for chunk in chunks:
        binary += b"\x00" * ((4 - len(binary) % 4) % 4)
        views.append({"buffer": 0, "byteOffset": len(binary), "byteLength": len(chunk)})
        binary += chunk
    gltf = {
        "asset": {"version": "2.0"},
        "buffers": [{"byteLength": len(binary)}],
        "bufferViews": views,
        "accessors": [{"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3",
                       "min": [0, 0, 0], "max": [1, 1, 0]}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}],
        "nodes": [{"mesh": 0}], "scenes": [{"nodes": [0]}], "scene": 0,
        "images": [{"bufferView": i + 1, "mimeType": "image/png"} for i in range(len(images))],
    }
    write_glb(path, gltf, binary)


def test_optimise_downscales_and_keeps_geometry(tmp_path):
    source, dest = tmp_path / "in.glb", tmp_path / "out.glb"
    _glb_with_textures(source, [_png(1024, (180, 160, 140)),
                                _png(256, (10, 20, 30, 128), mode="RGBA")])

    optimise_glb(source, dest, max_px=512)

    gltf, binary = read_glb(dest)
    assert _check_glb(dest) is None
    # Geometry bytes are untouched.
    view = gltf["bufferViews"][0]
    assert binary[view["byteOffset"]:view["byteOffset"] + 36] == struct.pack(
        "<9f", 0, 0, 0, 1, 0, 0, 0, 1, 0)
    # The opaque map became a 512px JPEG; the translucent one stayed PNG.
    first, second = gltf["images"]
    assert first["mimeType"] == "image/jpeg" and second["mimeType"] == "image/png"
    for image_def, size in ((first, 512), (second, 256)):
        v = gltf["bufferViews"][image_def["bufferView"]]
        assert v["byteOffset"] % 4 == 0
        with Image.open(io.BytesIO(binary[v["byteOffset"]:v["byteOffset"] + v["byteLength"]])) as im:
            assert im.size == (size, size)
    assert "Amazon.com" in gltf["asset"]["copyright"]


def test_truncated_download_is_detected(tmp_path):
    source = tmp_path / "in.glb"
    _glb_with_textures(source, [_png(64, (1, 2, 3))])
    data = source.read_bytes()
    source.write_bytes(data[:-10])
    assert "truncated" in _check_glb(source)
    source.write_bytes(b"<html>Access Denied</html>")
    assert "not a GLB" in _check_glb(source)


def test_registry_entries_carry_licence(tmp_path):
    from scripts import abo_pipeline as pipeline
    for key in ("license", "license_url", "creator", "attribution", "commercial_use"):
        assert pipeline.LICENSE[key]
    assert pipeline.LICENSE["license"] == "CC BY 4.0"
    json.dumps(pipeline.LICENSE)
