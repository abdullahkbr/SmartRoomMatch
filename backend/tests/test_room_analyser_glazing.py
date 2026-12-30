"""Tall windows made of panes, and the wall between two windows is not a door."""
import cv2
import numpy as np

from app.services.room_analyser import RegionBox, door_between_windows, glazing_windows


def _room_with_tall_window(bars=True):
    """Grey wall, a floor, and a tall window of 2 x 4 bright panes split by dark bars."""
    img = np.full((400, 500), 110, np.uint8)
    img[300:, :] = 140                                    # floor
    x0, y0, pw, ph, bar = 380, 60, 22, 50, 6
    img[y0 - bar:y0 + 4 * (ph + bar), x0 - bar:x0 + 2 * (pw + bar)] = 25   # frame and bars
    for c in range(2):
        for r in range(4):
            x, y = x0 + c * (pw + bar), y0 + r * (ph + bar)
            img[y:y + ph, x:x + pw] = 235
    if not bars:
        img[y0:y0 + 4 * (ph + bar) - bar, x0:x0 + 2 * (pw + bar) - bar] = 235
    return img


def test_tall_paned_window_is_found():
    found = glazing_windows(_room_with_tall_window())
    assert len(found) == 1
    w = found[0]
    assert w.x <= 380 and w.x + w.w >= 380 + 2 * 28 - 6
    assert w.y <= 60 and w.h >= 4 * 50


def test_plain_wall_and_floor_reflections_are_not_windows():
    img = np.full((400, 500), 110, np.uint8)
    img[300:, :] = 140
    img[330:360, 50:250] = 240          # wide, short bright patch on the floor
    img[340:370, 280:420] = 240
    assert glazing_windows(img) == []


def test_a_single_bright_rectangle_is_left_to_the_strict_check():
    assert glazing_windows(_room_with_tall_window(bars=False)) == []


def test_skips_windows_already_found():
    img = _room_with_tall_window()
    first = glazing_windows(img)
    assert glazing_windows(img, existing=first) == []


def test_never_raises():
    assert glazing_windows(None) == []


def test_wall_between_two_windows_is_not_a_door():
    windows = [RegionBox(457, 103, 61, 297), RegionBox(552, 124, 39, 331)]
    pier = RegionBox(501, 104, 47, 181)
    assert door_between_windows(pier, windows, 591)
    real_door = RegionBox(100, 120, 60, 200)
    assert not door_between_windows(real_door, windows, 591)
    assert not door_between_windows(real_door, [], 591)
