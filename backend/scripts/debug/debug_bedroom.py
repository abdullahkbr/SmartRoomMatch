"""Analyze bedroom image to understand why false positives occur."""
import cv2, sys, numpy as np
sys.path.insert(0, ".")
from app.services.room_analyser import RoomAnalyser

# Bedroom image
img = cv2.imread("storage/uploads/1132a5e6c73c43a4b06afc51df02ae6f_original.jpeg")
h, w = img.shape[:2]
gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
print(f"Bedroom: {w}x{h}")

ra = RoomAnalyser()
floor_mask, floor_box = ra._detect_floor(img, h, w)
print(f"Floor box: y={floor_box.y} ({floor_box.y/h*100:.1f}%)")

# What brightness values are in the false positive door areas?
# From test: Door[0]=(0,45) 128x225, Door[1]=(1472,45) 128x225, Door[2]=(64,120) 128x225
items = [("FP door0", 0, 45, 128, 225), ("FP door1", 1472, 45, 128, 225), ("FP door2", 64, 120, 128, 225)]
for label, x, y, dw, dh in items:
    region = gray[y:y+dh, x:x+dw]
    print(f"  {label} ({x},{y}) {dw}x{dh}: mean={region.mean():.0f} std={region.std():.1f} min={region.min()} max={region.max()}")
    # What's above this region?
    above_y = max(0, y-30)
    above = gray[above_y:y, x:x+dw]
    if above.size > 0:
        print(f"    Above: mean={above.mean():.0f}")
    # Bottom position vs floor
    print(f"    Bottom: y={y+dh}, floor: y={floor_box.y}, gap={floor_box.y - (y+dh)}")

# Living room image
print()
img2 = cv2.imread("storage/uploads/425679d5f31f43e1a96274503ce41173_original.jpg")
h2, w2 = img2.shape[:2]
gray2 = cv2.cvtColor(img2, cv2.COLOR_BGR2GRAY)
print(f"Living room: {w2}x{h2}")

floor_mask2, floor_box2 = ra._detect_floor(img2, h2, w2)
print(f"Floor box: y={floor_box2.y} ({floor_box2.y/h2*100:.1f}%)")

# False positive doors: (1015,431) 65x177, (903,30) 86x152, (946,30) 86x152
for label, x, y, dw, dh in [("FP door0", 1015, 431, 65, 177), ("FP door1", 903, 30, 86, 152)]:
    region = gray2[y:y+dh, x:x+dw]
    print(f"  {label} ({x},{y}) {dw}x{dh}: mean={region.mean():.0f} std={region.std():.1f}")
    print(f"    Bottom: y={y+dh}, floor: y={floor_box2.y}")
    # Edge check
    right_edge = x + dw
    print(f"    Right edge at x={right_edge}, image width={w2}, at edge={right_edge >= w2-5}")

# Product shot (chair) - should have 0 doors
print()
img3 = cv2.imread("storage/uploads/c09cf125a5fa4be697950bb708a026c1_original.jpg")
h3, w3 = img3.shape[:2]
gray3 = cv2.cvtColor(img3, cv2.COLOR_BGR2GRAY)
print(f"Chair product: {w3}x{h3}")
floor_mask3, floor_box3 = ra._detect_floor(img3, h3, w3)
print(f"Floor box: y={floor_box3.y} ({floor_box3.y/h3*100:.1f}%)")
# False positive: (516,96) 86x180, (473,156) 86x180, (559,156) 86x180
for label, x, y, dw, dh in [("FP door0", 516, 96, 86, 180)]:
    region = gray3[y:y+dh, x:x+dw]
    print(f"  {label} ({x},{y}) {dw}x{dh}: mean={region.mean():.0f} std={region.std():.1f}")
    print(f"    Bottom: y={y+dh}, floor: y={floor_box3.y}")
