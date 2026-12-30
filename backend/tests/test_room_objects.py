"""Existing-object classification (cv/room_objects.py): what is physical, what is a picture of an object."""

from dataclasses import dataclass

import numpy as np
import pytest

from app.cv import room_objects as ro
from app.cv.scene_elements import ElementBox

SIZE = (200, 150)                       # (width, height)
SHAPE = (SIZE[1], SIZE[0])


@dataclass
class Yolo:
    label: str
    confidence: float
    x: int
    y: int
    w: int
    h: int
    polygon: list | None = None


def _mask(x, y, w, h):
    m = np.zeros(SHAPE, np.uint8)
    m[y:y + h, x:x + w] = 255
    return m


def _item(label, x, y, w, h, conf=0.8):
    return ElementBox(label=label, x=x, y=y, w=w, h=h, area_fraction=w * h / (SIZE[0] * SIZE[1]),
                      confidence=conf, mask=_mask(x, y, w, h))


def _floor(top=110):
    return _mask(0, top, SIZE[0], SHAPE[0] - top)


def _detect(items=(), yolo=(), picture=None, floor=None, quality=None):
    return ro.detect_room_objects(SIZE, list(items), list(yolo), picture_mask=picture,
                                  floor_mask=floor if floor is not None else _floor(), quality=quality)


# ── Physical objects ─────────────────────────────────────────────────────

def test_a_sofa_standing_on_the_floor_is_physical_with_its_evidence_kept():
    objs, kinds = _detect(items=[_item("sofa", 20, 70, 80, 40)])
    (o,) = objs
    assert o["kind"] == ro.KIND_PHYSICAL and o["blocks_floor"] is True
    assert o["label"] == "sofa" and o["category"] == ro.SEATING
    assert o["confidence"] == pytest.approx(0.8) and o["sources"] == ["segmentation"]
    assert o["box"] == {"x": 20, "y": 70, "w": 80, "h": 40}
    assert o["floor_contact"]["status"] == "seen" and o["floor_contact"]["row"] == 109
    assert len(o["polygon"]) >= 4 and all(len(p) == 2 for p in o["polygon"])
    assert kinds[90, 50] == ro.KIND_CODE[ro.KIND_PHYSICAL] and kinds[10, 10] == 0


def test_yolo_and_segmentation_describe_one_object_and_keep_both_sources():
    objs, _ = _detect(items=[_item("sofa", 20, 70, 80, 40, conf=0.7)],
                      yolo=[Yolo("Sofa / Couch", 0.6, 22, 72, 76, 38)])
    (o,) = objs
    assert o["sources"] == ["yolo", "segmentation"]
    assert o["confidence"] == pytest.approx(0.8)                       # agreement lifts it a little
    assert o["label"] == "sofa"


def test_two_objects_stay_two_and_get_stable_ids():
    objs, _ = _detect(items=[_item("sofa", 10, 70, 60, 40), _item("cabinet", 120, 50, 40, 60)])
    assert [o["id"] for o in objs] == ["O1", "O2"]
    assert {o["label"] for o in objs} == {"sofa", "cabinet"}


def test_things_that_are_not_room_furniture_are_ignored():
    objs, _ = _detect(yolo=[Yolo("Person", 0.9, 20, 60, 30, 50), Yolo("Cup", 0.9, 100, 100, 10, 10)])
    assert objs == []


# ── Wall pictures are not obstacles ──────────────────────────────────────

def test_a_sofa_inside_a_painting_is_a_wall_picture_not_a_floor_object():
    picture = _mask(30, 20, 80, 60)                         # the poster
    objs, kinds = _detect(yolo=[Yolo("Sofa / Couch", 0.8, 45, 35, 50, 30)], picture=picture)
    (o,) = objs
    assert o["kind"] == ro.KIND_PICTURE and o["blocks_floor"] is False
    assert any("painting, poster or mirror" in r for r in o["reasons"])
    assert kinds[45, 60] == ro.KIND_CODE[ro.KIND_PICTURE]


def test_a_segmented_object_surrounded_by_picture_pixels_is_a_picture():
    picture = _mask(30, 20, 80, 60)
    picture[40:70, 50:90] = 0                                # the object's own pixels are not "painting"
    objs, _ = _detect(items=[_item("sofa", 50, 40, 40, 30)], picture=picture)
    assert objs[0]["kind"] == ro.KIND_PICTURE


def test_a_real_sofa_beside_a_painting_stays_physical():
    picture = _mask(120, 10, 40, 30)                          # a picture on a far part of the wall
    objs, _ = _detect(items=[_item("sofa", 20, 70, 80, 40)], picture=picture)
    assert objs[0]["kind"] == ro.KIND_PHYSICAL


# ── Doubt is reported, never turned into an obstacle ─────────────────────

def test_low_confidence_is_uncertain_and_does_not_block():
    objs, _ = _detect(items=[_item("sofa", 20, 70, 80, 40, conf=0.2)])
    (o,) = objs
    assert o["kind"] == ro.KIND_UNCERTAIN and o["blocks_floor"] is False
    assert any("confidence" in r for r in o["reasons"])


def test_a_floor_standing_type_with_no_floor_contact_is_uncertain():
    objs, _ = _detect(items=[_item("sofa", 20, 20, 60, 30)])      # floats high on the wall
    assert objs[0]["kind"] == ro.KIND_UNCERTAIN
    assert objs[0]["floor_contact"]["status"] == "none"


def test_a_hanging_lamp_or_wall_tv_is_kept_but_is_not_a_floor_obstacle():
    objs, kinds = _detect(items=[_item("lamp", 90, 5, 12, 20), _item("television", 20, 20, 40, 25)])
    assert {o["kind"] for o in objs} == {ro.KIND_ELEVATED}
    assert not any(o["blocks_floor"] for o in objs)
    assert kinds[10, 95] == ro.KIND_CODE[ro.KIND_ELEVATED]


def test_a_missing_floor_makes_floor_standing_objects_doubtful_unless_confident():
    objs, _ = ro.detect_room_objects(
        SIZE, [_item("sofa", 20, 70, 80, 40, conf=0.5), _item("cabinet", 120, 60, 40, 50, conf=0.9)], [],
        floor_mask=None)
    by = {o["label"]: o for o in objs}
    assert by["sofa"]["kind"] == ro.KIND_UNCERTAIN
    assert by["cabinet"]["kind"] == ro.KIND_PHYSICAL
    assert any("floor was not found" in r for r in by["cabinet"]["reasons"])


def test_an_object_cut_by_the_photos_bottom_edge_stands_on_the_floor_below_it():
    objs, _ = _detect(items=[_item("sofa", 20, 100, 80, 50)])      # runs to the last row
    assert objs[0]["floor_contact"]["status"] == "frame_edge"
    assert objs[0]["kind"] == ro.KIND_PHYSICAL
    assert any("past the bottom of the photo" in r for r in objs[0]["reasons"])


def test_a_plant_whose_base_is_hidden_behind_a_sofa_is_physical_but_estimated():
    sofa = _item("sofa", 10, 80, 80, 30)
    plant = _item("plant", 20, 30, 30, 50)                          # ends where the sofa begins
    objs, _ = _detect(items=[sofa, plant])
    by = {o["label"]: o for o in objs}
    assert by["plant"]["floor_contact"]["status"] == "occluded"
    assert by["plant"]["floor_contact"]["occluded_by"] == by["sofa"]["id"]
    assert by["plant"]["kind"] == ro.KIND_PHYSICAL
    assert any("hidden behind another object" in r for r in by["plant"]["reasons"])


# ── Image quality ────────────────────────────────────────────────────────

@pytest.mark.parametrize("w,h,status", [(227, 148, "too_small"), (500, 375, "low"),
                                         (640, 480, "ok"), (1280, 720, "ok")])
def test_image_quality_by_size(w, h, status):
    q = ro.assess_image_quality(w, h)
    assert q["status"] == status
    assert bool(q["message"]) == (status != "ok")


def test_a_tiny_photo_needs_more_confidence_before_an_object_blocks():
    item = _item("sofa", 20, 70, 80, 40, conf=0.55)
    ok, _ = _detect(items=[item], quality=ro.assess_image_quality(1280, 720))
    tiny, _ = _detect(items=[item], quality=ro.assess_image_quality(227, 148))
    assert ok[0]["kind"] == ro.KIND_PHYSICAL
    assert tiny[0]["kind"] == ro.KIND_UNCERTAIN and tiny[0]["reliability"] == "low_resolution"


def test_the_users_227_by_148_photo_is_reported_as_too_small_not_silently_accepted():
    q = ro.assess_image_quality(227, 148)
    assert q["status"] == "too_small" and "227×148" in q["message"]


# ── Lessons from a real living-room photo ────────────────────────────────

def test_a_small_plant_inside_a_sofas_box_is_its_own_object_not_the_sofa():
    sofa = _item("sofa", 10, 60, 120, 50)
    objs, _ = _detect(items=[sofa], yolo=[Yolo("Potted Plant", 0.8, 50, 62, 20, 20)])
    by = {o["label"]: o for o in objs}
    assert set(by) == {"sofa", "plant"}
    assert by["sofa"]["box"] == {"x": 10, "y": 60, "w": 120, "h": 50} and by["sofa"]["sources"] == ["segmentation"]
    assert by["plant"]["sources"] == ["yolo"]


def test_a_weaker_duplicate_inside_a_stronger_detection_is_dropped():
    objs, _ = _detect(items=[_item("sofa", 10, 60, 120, 50, conf=0.85)],
                      yolo=[Yolo("Chair", 0.30, 70, 62, 50, 46)])         # the chaise, reported as a chair
    assert [o["label"] for o in objs] == ["sofa"]


def test_two_neighbouring_pieces_of_the_same_kind_are_both_kept():
    objs, _ = _detect(items=[_item("chair", 10, 70, 30, 40), _item("chair", 60, 70, 30, 40)])
    assert len(objs) == 2


def test_a_plant_in_a_basket_a_little_above_the_floor_still_stands_on_it():
    plant = _item("plant", 20, 40, 20, 61)                    # foliage ends 10 rows above the floor
    cabinet = _item("cabinet", 80, 40, 20, 61)                # same geometry, not a plant
    objs, _ = _detect(items=[plant, cabinet])
    by = {o["label"]: o for o in objs}
    assert by["plant"]["kind"] == ro.KIND_PHYSICAL
    assert by["cabinet"]["kind"] == ro.KIND_UNCERTAIN          # furniture is held to the strict reach


def test_a_plant_on_a_shelf_well_above_the_floor_is_not_a_floor_obstacle():
    objs, _ = _detect(items=[_item("plant", 20, 20, 20, 40)])
    assert objs[0]["kind"] == ro.KIND_ELEVATED
