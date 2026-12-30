"""Windows and doors: a lit wall is not a window, a panel is not a door."""

import numpy as np
import pytest

from app.cv import scene_elements as se
from app.services import room_analyser as ra
from app.services.room_analyser import RegionBox, RoomAnalyser, vet_classical_windows
from tests.test_scene_elements import H, ID2LABEL, W, _photo, conf, room


def _wall_mask(h=H, w=W, *, hole=None):
    mask = np.ones((h, w), np.uint8)
    if hole:
        x, y, bw, bh = hole
        mask[y:y + bh, x:x + bw] = 0
    return mask


# ── Windows: the cross-check ──────────────────────────────────────────────

def test_a_bright_patch_the_segmentation_calls_wall_is_not_a_window():
    box = RegionBox(100, 40, 120, 80, source="classical")
    kept_m, kept_b, doubtful = vet_classical_windows([np.zeros((H, W), np.uint8)], [box], _wall_mask())
    assert kept_b == [] and doubtful == [box] and box.confidence == ra.CLASSICAL_WINDOW_CONFIDENCE[0]


def test_a_patch_that_is_not_wall_and_sits_in_a_wall_is_kept_with_more_confidence():
    box = RegionBox(100, 40, 60, 80, source="classical")
    wall = _wall_mask(hole=(100, 40, 60, 80))                 # the model did not call the patch wall
    _, kept, doubtful = vet_classical_windows([None], [box], wall)
    assert kept == [box] and doubtful == []
    assert box.confidence == ra.CLASSICAL_WINDOW_CONFIDENCE[2]


def test_a_patch_partly_wall_gets_the_middle_confidence():
    box = RegionBox(100, 40, 100, 80, source="classical")
    wall = _wall_mask(hole=(100, 40, 60, 80))                 # 40 % of the box is wall
    vet_classical_windows([None], [box], wall)
    assert box.confidence == ra.CLASSICAL_WINDOW_CONFIDENCE[1]


def test_a_patch_floating_outside_any_wall_is_doubted():
    box = RegionBox(100, 40, 60, 80, source="classical")
    nowhere = np.zeros((H, W), np.uint8)                      # no wall anywhere near it
    _, kept, doubtful = vet_classical_windows([None], [box], nowhere)
    assert kept == [] and doubtful == [box]


def test_without_a_segmentation_nothing_is_cross_checked_and_confidence_is_lowest():
    box = RegionBox(100, 40, 60, 80, source="classical")
    _, kept, doubtful = vet_classical_windows([None], [box], None)
    assert kept == [box] and doubtful == [] and box.confidence == ra.CLASSICAL_WINDOW_CONFIDENCE[0]


def test_classical_window_confidence_never_reaches_a_segmentation_level():
    assert max(ra.CLASSICAL_WINDOW_CONFIDENCE) <= 0.5 and ra.CLASSICAL_DOOR_CONFIDENCE <= 0.5
    assert list(ra.CLASSICAL_WINDOW_CONFIDENCE) == sorted(ra.CLASSICAL_WINDOW_CONFIDENCE)


def _bright_patch_photo(*, labelled_wall):
    img = _photo()
    img[30:90, 100:190] = 245                                  # a lit, flat, window-sized patch
    seg = room()
    if not labelled_wall:
        seg[30:90, 100:190] = 8                                # the model called it something else
    return img, se.extract_elements(seg, ID2LABEL, conf())


def test_the_analyser_reports_a_wall_patch_as_uncertain_not_as_an_opening():
    img, sem = _bright_patch_photo(labelled_wall=True)
    _, regions = RoomAnalyser().analyse(img, semantic=sem)
    assert regions.sources["windows"] == "classical"
    assert regions.windows == []
    assert [b.to_dict()["source"] for b in regions.uncertain_windows] == ["classical"]
    assert all("confidence" in b.to_dict() for b in regions.uncertain_windows)
    assert regions.summary()["window_count"] == 0 and len(regions.summary()["uncertain_windows"]) == 1


def test_a_window_the_model_did_not_call_wall_is_still_found():
    img, sem = _bright_patch_photo(labelled_wall=False)
    _, regions = RoomAnalyser().analyse(img, semantic=sem)
    assert len(regions.windows) == 1 and regions.windows[0].source == "classical"
    assert regions.windows[0].confidence is not None and regions.windows[0].confidence <= 0.5


def test_a_segmentation_window_carries_the_models_confidence():
    seg = room()
    seg[30:90, 30:80] = 3
    sem = se.extract_elements(seg, ID2LABEL, conf(0.88))
    _, regions = RoomAnalyser().analyse(_photo(), semantic=sem)
    assert regions.windows[0].source == "segmentation" and regions.windows[0].confidence == pytest.approx(0.88, abs=0.01)
    assert regions.windows[0].to_dict()["confidence"] == 0.88


# ── Doors: geometry ───────────────────────────────────────────────────────

def _doors(seg, value=0.9):
    return se.extract_elements(seg, ID2LABEL, conf(value))


def test_a_squat_door_labelled_patch_is_uncertain():
    """The false door measured offline: 48 x 61 in a 359-px-high frame (1.27:1, 17 % of the height)."""
    seg = room(floor_top=150)
    seg[110:150, 0:30] = 4                                     # 30 x 40 in a 240-px frame: 17 %, 1.33:1
    el = _doors(seg)
    assert el.doors == [] and len(el.uncertain_doors) == 1


@pytest.mark.parametrize("rows,cols,kept", [
    ((90, 150), (200, 240), True),        # 40 x 60 = 1.5:1, 25 % of the height: a door
    ((100, 150), (200, 240), False),      # 40 x 50 = 1.25:1: not clearly taller than wide
    ((105, 150), (200, 230), False),      # 30 x 45 = 1.5:1 but 19 % of the height: too short
    ((70, 150), (100, 200), True),        # 100 x 80, 33 % of the height: a wide opening
    ((100, 150), (100, 220), False),      # 120 x 50: a cabinet front
])
def test_door_shape_boundaries(rows, cols, kept):
    seg = room(floor_top=150)
    seg[rows[0]:rows[1], cols[0]:cols[1]] = 4
    el = _doors(seg)
    assert (len(el.doors) == 1) is kept and (len(el.uncertain_doors) == 1) is (not kept)


def test_a_door_floating_above_the_floor_is_uncertain_not_discarded_silently():
    seg = room(floor_top=150)
    seg[60:110, 20:60] = 4                                     # 50 px above the floor: panelling
    el = _doors(seg)
    assert el.doors == [] and len(el.uncertain_doors) == 1


def test_a_real_door_still_passes_every_rule():
    seg = room(floor_top=150)
    seg[60:150, 230:270] = 4
    el = _doors(seg)
    assert len(el.doors) == 1 and el.uncertain_doors == []


# ── Doors: cross-checking the two detectors ──────────────────────────────

def _sem_with_door(value):
    seg = room(floor_top=150)
    seg[60:150, 230:270] = 4
    return se.extract_elements(seg, ID2LABEL, conf(value))


def test_a_weak_door_label_stands_only_when_the_edge_detector_agrees(monkeypatch):
    sem = _sem_with_door(0.5)                                  # below DOOR_SOLO_CONFIDENCE
    agree = RegionBox(228, 58, 44, 92)
    monkeypatch.setattr(RoomAnalyser, "_detect_doors", lambda *a, **k: ([np.zeros((H, W), np.uint8)], [agree]))
    _, regions = RoomAnalyser().analyse(_photo(), semantic=sem)
    assert len(regions.doors) == 1 and regions.doors[0].confidence == pytest.approx(0.5, abs=0.01)
    monkeypatch.setattr(RoomAnalyser, "_detect_doors", lambda *a, **k: ([], []))
    _, regions = RoomAnalyser().analyse(_photo(), semantic=sem)
    assert regions.doors == [] and len(regions.uncertain_doors) == 1
    assert regions.uncertain_doors[0].source == "segmentation"


def test_a_confident_door_label_needs_no_second_opinion(monkeypatch):
    sem = _sem_with_door(0.9)
    monkeypatch.setattr(RoomAnalyser, "_detect_doors", lambda *a, **k: ([], []))
    _, regions = RoomAnalyser().analyse(_photo(), semantic=sem)
    assert len(regions.doors) == 1 and regions.doors[0].source == "segmentation"


def test_with_a_usable_segmentation_an_edge_only_door_is_reported_not_drawn(monkeypatch):
    """Panelling, lamps and cabinets fool the edge detector; the model found no door here."""
    seg = room(floor_top=150)
    sem = se.extract_elements(seg, ID2LABEL, conf())
    box = RegionBox(40, 40, 50, 110)
    monkeypatch.setattr(RoomAnalyser, "_detect_doors", lambda *a, **k: ([np.zeros((H, W), np.uint8)], [box]))
    _, regions = RoomAnalyser().analyse(_photo(), semantic=sem)
    assert regions.doors == []
    assert [(b.x, b.y, b.source) for b in regions.uncertain_doors] == [(40, 40, "classical")]


def test_an_edge_door_overlapping_a_doubtful_door_label_is_accepted(monkeypatch):
    seg = room(floor_top=150)
    seg[110:150, 40:60] = 4                                    # a squat door-labelled patch (uncertain)
    sem = se.extract_elements(seg, ID2LABEL, conf(0.6))
    assert sem.doors == [] and len(sem.uncertain_doors) == 1
    overlapping = RegionBox(38, 100, 26, 50)
    monkeypatch.setattr(RoomAnalyser, "_detect_doors", lambda *a, **k: ([np.zeros((H, W), np.uint8)], [overlapping]))
    _, regions = RoomAnalyser().analyse(_photo(), semantic=sem)
    assert len(regions.doors) == 1 and regions.doors[0].source == "classical"


def test_without_a_usable_segmentation_the_edge_detector_works_as_before(monkeypatch):
    sem = se.extract_elements(None, ID2LABEL, None)
    box = RegionBox(40, 40, 50, 110)
    monkeypatch.setattr(RoomAnalyser, "_detect_doors", lambda *a, **k: ([np.zeros((H, W), np.uint8)], [box]))
    _, regions = RoomAnalyser().analyse(_photo(), semantic=sem)
    assert [(b.x, b.source) for b in regions.doors] == [(40, "classical")]
    assert regions.doors[0].confidence == ra.CLASSICAL_DOOR_CONFIDENCE and regions.uncertain_doors == []


def test_uncertain_candidates_never_become_room_openings_in_3d():
    """scan.json carries them for reporting; the 3D room builds openings from `doors`/`windows` only."""
    from app.services import room_3d_service as r3d
    meta = {"windows": [], "doors": [],
            "uncertain_windows": [{"x": 400, "y": 35, "w": 325, "h": 234, "source": "classical", "confidence": 0.25}],
            "uncertain_doors": [{"x": 0, "y": 206, "w": 48, "h": 61, "source": "segmentation"}]}
    cam = r3d.RoomCamera(vpx=640.0, vpy=400.0, f=1000.0, fy=1000.0, cx=2.0, cy=1.4, cz=5.0,
                         width=4.0, length=5.0, height=3.0)
    assert r3d.openings_from_boxes(meta, cam) == []


def test_region_boxes_round_trip_their_confidence_only_when_they_have_one():
    assert "confidence" not in RegionBox(1, 2, 3, 4).to_dict()
    assert RegionBox(1, 2, 3, 4, source="classical", confidence=0.256).to_dict()["confidence"] == 0.26
