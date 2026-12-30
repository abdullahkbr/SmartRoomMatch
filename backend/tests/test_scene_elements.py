"""Room elements read from the SegFormer label map, and how the analyser uses them."""

import numpy as np
import pytest

from app.cv import scene_elements as se
from app.cv.scene_parse import SceneParser
from app.services.image_processor import measurement_masks
from app.services.room_analyser import RegionBox, RoomAnalyser

ID2LABEL = {
    0: "wall", 1: "floor, flooring", 2: "ceiling", 3: "windowpane, window",
    4: "door, double door", 5: "sofa, couch, lounge", 6: "wardrobe, closet, press",
    7: "rug, carpet, carpeting", 8: "plant, flora, plant life", 9: "person",
}
H, W = 240, 320


def room(*, floor_top=150) -> np.ndarray:
    """Wall above, floor below; ids as in ID2LABEL."""
    seg = np.zeros((H, W), dtype=np.int32)          # wall
    seg[:12, :] = 2                                 # ceiling strip
    seg[floor_top:, :] = 1                          # floor
    return seg


def conf(value=0.9, shape=(H, W)) -> np.ndarray:
    return np.full(shape, value, dtype=np.float32)


# ── extraction ─────────────────────────────────────────────────────────────

def test_floor_walls_windows_doors_and_furniture_are_read_from_labels():
    seg = room()
    seg[40:100, 40:100] = 3          # window
    seg[60:150, 230:270] = 4         # door, tall, reaches the floor
    seg[100:150, 120:200] = 6        # wardrobe against the wall
    seg[160:200, 60:140] = 5         # sofa on the floor

    el = se.extract_elements(seg, ID2LABEL, conf())

    assert el.usable and el.floor_ok
    assert el.floor_fraction == pytest.approx(0.36 - 40 * 80 / (H * W), abs=0.02)
    assert len(el.windows) == 1
    w = el.windows[0]
    assert (w.x, w.y, w.w, w.h) == (40, 40, 60, 60)
    assert len(el.doors) == 1 and (el.doors[0].x, el.doors[0].h) == (230, 90)
    assert el.walls, "the remaining wall must be reported"
    labels = {i.label for i in el.items}
    assert {"wardrobe", "sofa"} <= labels


def test_floor_includes_rug_because_a_rug_is_standable():
    seg = room()
    seg[170:220, 100:220] = 7
    el = se.extract_elements(seg, ID2LABEL, conf())
    assert el.floor_mask[190, 150] == 255
    assert el.floor_mask[190, 10] == 255


def test_furniture_standing_on_the_floor_is_not_floor():
    seg = room()
    seg[160:200, 60:140] = 5
    el = se.extract_elements(seg, ID2LABEL, conf())
    assert el.floor_mask[180, 100] == 0


# ── missing / incomplete / low-confidence segmentation ─────────────────────

@pytest.mark.parametrize("seg,labels,reason", [
    (None, ID2LABEL, "no_segmentation"),
    (np.zeros((H, W, 3), np.int32), ID2LABEL, "no_segmentation"),
    (room(), {}, "no_labels"),
    (room(), None, "no_labels"),
])
def test_missing_segmentation_is_unusable_not_an_error(seg, labels, reason):
    el = se.extract_elements(seg, labels, None)
    assert not el.usable and el.reason == reason
    assert el.windows == [] and el.doors == [] and el.floor_mask is None


def test_a_low_confidence_parse_as_a_whole_is_unusable():
    el = se.extract_elements(room(), ID2LABEL, conf(0.2))
    assert not el.usable and el.reason == "low_confidence"
    assert el.mean_confidence == pytest.approx(0.2, abs=1e-4)


def test_confidence_of_the_wrong_shape_is_ignored_not_trusted():
    el = se.extract_elements(room(), ID2LABEL, conf(0.1, shape=(10, 10)))
    assert el.usable and el.mean_confidence is None


def test_one_unsure_window_is_dropped_while_the_sure_door_stays():
    seg = room()
    seg[40:100, 40:100] = 3
    seg[60:150, 230:270] = 4
    c = conf(0.9)
    c[40:100, 40:100] = 0.30          # the model was guessing at the window
    el = se.extract_elements(seg, ID2LABEL, c)
    assert el.usable
    assert el.windows == []
    assert len(el.doors) == 1


def test_a_floor_sliver_is_not_believed():
    seg = room(floor_top=H - 3)       # ~1% of the frame
    el = se.extract_elements(seg, ID2LABEL, conf())
    assert el.usable and not el.floor_ok


def test_an_unsure_floor_is_not_believed():
    c = conf(0.9)
    c[150:, :] = 0.40
    el = se.extract_elements(room(), ID2LABEL, c)
    assert el.usable and el.floor_fraction > se.MIN_FLOOR_FRACTION
    assert not el.floor_ok


def test_a_window_split_by_a_mullion_is_one_window():
    seg = room()
    seg[40:100, 40:75] = 3
    seg[40:100, 77:112] = 3           # 2px mullion
    el = se.extract_elements(seg, ID2LABEL, conf())
    assert len(el.windows) == 1
    assert el.windows[0].w >= 70   # 40..111


def test_an_oversized_window_is_a_mislabelled_wall():
    seg = room()
    seg[10:150, 10:310] = 3           # most of the frame
    el = se.extract_elements(seg, ID2LABEL, conf())
    assert el.windows == []


def test_specks_are_not_windows():
    seg = room()
    seg[50:53, 50:53] = 3
    assert se.extract_elements(seg, ID2LABEL, conf()).windows == []


def test_a_wide_low_door_label_is_rejected_but_a_wide_tall_opening_is_kept():
    low = room()
    low[120:150, 40:200] = 4          # 160 x 30: a cabinet front, not a door
    assert se.extract_elements(low, ID2LABEL, conf()).doors == []
    tall = room()
    tall[60:150, 40:200] = 4          # 160 x 90: sliding door
    assert len(se.extract_elements(tall, ID2LABEL, conf()).doors) == 1


# ── merging furniture ──────────────────────────────────────────────────────

def _item(label, x, y, w, h):
    return se.ElementBox(label, x, y, w, h, 0.05, 0.9, None)


def test_yolo_and_segmentation_describing_one_object_are_not_duplicated():
    items = [_item("sofa", 62, 158, 76, 44)]
    merged = se.merge_furniture(items, [("Couch", (60, 160, 80, 40))])
    assert len(merged) == 1
    assert merged[0]["label"] == "Couch" and merged[0]["source"] == "yolo+segmentation"


def test_what_only_the_segmentation_saw_is_added():
    items = [_item("wardrobe", 120, 100, 80, 50)]
    merged = se.merge_furniture(items, [("Chair", (10, 160, 30, 40))])
    by = {m["label"]: m["source"] for m in merged}
    assert by == {"Chair": "yolo", "wardrobe": "segmentation"}


def test_nothing_is_dropped_when_there_is_no_segmentation():
    merged = se.merge_furniture([], [("Chair", (10, 10, 30, 40))])
    assert merged == [{"label": "Chair", "x": 10, "y": 10, "w": 30, "h": 40, "source": "yolo"}]


# ── mask agreement ─────────────────────────────────────────────────────────

def test_mask_agreement():
    a = np.zeros((10, 10), np.uint8)
    a[:5] = 255
    assert se.mask_agreement(a, a.copy()) == 1.0
    b = np.zeros((10, 10), np.uint8)
    b[5:] = 255
    assert se.mask_agreement(a, b) == 0.0
    assert se.mask_agreement(a, np.zeros((5, 5), np.uint8)) is None
    assert se.mask_agreement(None, a) is None


# ── analyser: primary source, fallback, provenance ─────────────────────────

def _photo():
    rng = np.random.default_rng(3)
    img = np.full((H, W, 3), 170, np.uint8)
    img[150:, :] = (90, 110, 130)
    return np.clip(img + rng.integers(-6, 7, img.shape), 0, 255).astype(np.uint8)


def _semantic():
    seg = room()
    seg[30:90, 30:80] = 3
    seg[50:150, 240:280] = 4
    seg[100:150, 120:190] = 6
    return se.extract_elements(seg, ID2LABEL, conf())


def test_usable_segmentation_is_the_primary_source():
    sem = _semantic()
    _, regions = RoomAnalyser().analyse(_photo(), semantic=sem)
    assert regions.floor_source == "segmentation"
    assert regions.sources["windows"] == "segmentation"
    assert regions.sources["doors"] == "segmentation"
    assert regions.sources["walls"] == "segmentation"
    assert [(b.x, b.y, b.w, b.h) for b in regions.windows] == [(30, 30, 50, 60)]
    assert [(b.x, b.y) for b in regions.doors] == [(240, 50)]
    assert regions.summary()["floor_detected"] is True
    assert regions.summary()["floor_estimated"] is False


def test_overlay_is_painted_from_the_final_masks():
    img = _photo()
    sem = _semantic()
    annotated, regions = RoomAnalyser().analyse(img, semantic=sem)
    # Inside the window mask the picture changed (tinted); the same mask is
    # what the regions report, so overlay and measurement cannot disagree.
    win = regions.window_mask > 0
    assert win.any()
    changed = (annotated != img).any(axis=2)
    assert changed[win].mean() > 0.9
    assert se.mask_agreement(regions.window_mask, sem.windows[0].mask) == 1.0
    assert regions.floor_mask is sem.floor_mask


def test_measurement_uses_the_overlay_floor_when_segmentation_is_accepted():
    _, regions = RoomAnalyser().analyse(_photo(), semantic=_semantic())
    classical = np.zeros((H, W), np.uint8)
    placeable, floor = measurement_masks(regions, classical)
    assert floor is regions.floor_mask
    assert placeable is regions.floor_mask
    assert se.mask_agreement(floor, regions.floor_mask) == 1.0


def test_unusable_segmentation_falls_back_to_classical_detection():
    sem = se.extract_elements(None, ID2LABEL, None)
    _, regions = RoomAnalyser().analyse(_photo(), semantic=sem)
    assert regions.floor_source in ("classical", "estimated")
    assert regions.sources["windows"] == "classical"
    assert regions.sources["doors"] == "classical"
    assert regions.sources["walls"] == "classical"


def test_a_window_the_model_did_not_see_is_left_to_the_classical_detector():
    seg = room()
    seg[100:150, 120:190] = 6
    sem = se.extract_elements(seg, ID2LABEL, conf())
    _, regions = RoomAnalyser().analyse(_photo(), semantic=sem)
    assert regions.sources["floor"] == "segmentation"
    assert regions.sources["windows"] == "classical"


def test_an_invented_floor_is_never_reported_as_detected():
    # A fine black/white checkerboard: no uniform surface for the colour
    # growing to find, so the analyser has to fall back to a guess.
    yy, xx = np.indices((H, W))
    board = (((yy // 6) + (xx // 6)) % 2 * 255).astype(np.uint8)
    noise = np.dstack([board] * 3)
    annotated, regions = RoomAnalyser().analyse(noise)
    summary = regions.summary()
    assert regions.floor_source == "estimated"
    assert summary["floor_detected"] is False
    assert summary["floor_estimated"] is True
    assert summary["floor_source"] == "estimated"
    # And the picture says so: the estimate is orange, not detection-green.
    orange = np.all(np.abs(annotated.astype(int) - np.array([0, 165, 255])) < 60, axis=2)
    assert orange.sum() > 0


def test_a_floor_sliver_from_the_model_is_not_used_so_classical_runs():
    sem = se.extract_elements(room(floor_top=H - 3), ID2LABEL, conf())
    _, regions = RoomAnalyser().analyse(_photo(), semantic=sem)
    assert regions.floor_source != "segmentation"


def test_furniture_only_the_segmentation_found_blocks_the_floor():
    img = _photo()
    seg = room()
    seg[150:215, 60:260] = 6          # a wardrobe-labelled mass reaching down
    sem = se.extract_elements(seg, ID2LABEL, conf())
    clear = se.extract_elements(room(), ID2LABEL, conf())
    _, with_item = RoomAnalyser().analyse(img, semantic=sem)
    _, without = RoomAnalyser().analyse(img, semantic=clear)
    assert any(f["source"] == "segmentation" and f["label"] == "wardrobe"
               for f in with_item.furniture)
    open_with = 0 if with_item.placeable_mask is None else int((with_item.placeable_mask > 0).sum())
    open_without = 0 if without.placeable_mask is None else int((without.placeable_mask > 0).sum())
    assert open_with < open_without


def test_yolo_names_win_and_are_merged_with_segmentation():
    sem = _semantic()
    _, regions = RoomAnalyser().analyse(
        _photo(), [RegionBox(122, 98, 66, 54)], semantic=sem, object_labels=["Cabinet"],
    )
    names = {(f["label"], f["source"]) for f in regions.furniture}
    assert ("Cabinet", "yolo+segmentation") in names


def test_without_semantic_the_analyser_behaves_as_before():
    img = _photo()
    a1, r1 = RoomAnalyser().analyse(img)
    assert r1.sources["furniture"] == "yolo"
    assert r1.floor_source in ("classical", "estimated")
    assert a1.shape == img.shape


# ── scene parser ───────────────────────────────────────────────────────────

def test_parse_scored_without_a_model_returns_nothing_instead_of_raising(monkeypatch):
    parser = SceneParser()
    monkeypatch.setattr(parser, "_ensure_loaded", lambda: False)
    assert parser.parse_scored(np.zeros((32, 32, 3), np.uint8)) == (None, None)
    assert parser.parse(np.zeros((32, 32, 3), np.uint8)) is None
    assert parser.parse_scored(None) == (None, None)


# ── false-positive handling ────────────────────────────────────────────────

def test_a_floor_length_narrow_window_is_reported_as_a_glass_door():
    seg = room()
    seg[40:150, 250:275] = 3          # 25 x 110, standing on the floor
    el = se.extract_elements(seg, ID2LABEL, conf())
    assert el.windows == []
    assert [d.label for d in el.doors] == ["glass door"]


def test_an_ordinary_window_above_the_floor_stays_a_window():
    seg = room()
    seg[40:100, 40:100] = 3
    el = se.extract_elements(seg, ID2LABEL, conf())
    assert len(el.windows) == 1 and el.doors == []


def test_a_door_shaped_patch_floating_above_the_floor_is_not_a_door():
    seg = room()
    seg[60:110, 20:60] = 4            # 50px above the floor: panelling, not a door
    assert se.extract_elements(seg, ID2LABEL, conf()).doors == []


def test_a_door_that_runs_off_the_bottom_of_the_frame_is_kept():
    seg = room()
    seg[100:, 40:90] = 4              # reaches the bottom edge, through the floor
    assert len(se.extract_elements(seg, ID2LABEL, conf()).doors) == 1


def test_a_reflection_hole_inside_an_empty_floor_is_filled_but_furniture_is_not():
    seg = room()
    seg[180:190, 100:120] = 0         # patch the model called wall, inside floor
    seg[180:215, 200:260] = 5         # sofa
    el = se.extract_elements(seg, ID2LABEL, conf())
    assert el.floor_mask[185, 110] == 255
    assert el.floor_mask[200, 230] == 0


def test_a_floor_under_six_percent_of_the_frame_is_not_believed():
    seg = room(floor_top=H - 8)       # 3.3% of the frame
    el = se.extract_elements(seg, ID2LABEL, conf())
    assert el.usable and not el.floor_ok


def test_a_classical_door_over_a_mirror_or_cabinet_is_dropped():
    img = _photo()
    seg = room()
    seg[30:150, 40:80] = 6            # the model sees a wardrobe where edges saw a door
    sem = se.extract_elements(seg, ID2LABEL, conf())
    box = RegionBox(40, 30, 40, 120)
    from app.services.room_analyser import _mostly_covered
    assert _mostly_covered(box, sem.not_door_mask)
    assert not _mostly_covered(RegionBox(200, 30, 40, 120), sem.not_door_mask)


# ── legend ─────────────────────────────────────────────────────────────────

def test_the_legend_is_below_the_photo_and_never_over_it():
    from app.services.room_analyser import append_legend
    img = _photo()
    out = append_legend(img)
    assert out.shape[1] == img.shape[1] and out.shape[0] > img.shape[0]
    assert np.array_equal(out[:H], img)            # not one photo pixel touched
    assert out[H:].any()


def test_the_legend_names_an_estimated_floor_in_the_estimate_colour():
    from app.services.room_analyser import CLR_FLOOR, CLR_FLOOR_ESTIMATED, append_legend
    img = _photo()
    est = append_legend(img, floor_estimated=True)[H:]
    det = append_legend(img, floor_estimated=False)[H:]

    def has(strip, colour):
        return bool(np.all(strip == np.array(colour, np.uint8), axis=2).any())
    assert has(est, CLR_FLOOR_ESTIMATED) and not has(est, CLR_FLOOR)
    assert has(det, CLR_FLOOR) and not has(det, CLR_FLOOR_ESTIMATED)


def test_a_narrow_image_wraps_the_legend_instead_of_cutting_it():
    from app.services.room_analyser import append_legend
    narrow = np.zeros((200, 160, 3), np.uint8)
    out = append_legend(narrow)
    wide = append_legend(np.zeros((200, 1600, 3), np.uint8))
    assert out.shape[0] - 200 > wide.shape[0] - 200   # more rows when narrower
