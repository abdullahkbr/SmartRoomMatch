"""Analyze hallway image to understand door characteristics for tuning."""
import cv2, sys, numpy as np
sys.path.insert(0, ".")

img = cv2.imread("storage/uploads/19954696efa2427d91a045f527187a2c_original.jpeg")
h, w = img.shape[:2]
print(f"Hallway image: {w}x{h}")
gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)

# Sample brightness at various points
points = [
    (450, 400, "door center area"),
    (450, 800, "door lower area"),
    (100, 400, "left wall"),
    (800, 400, "right wall"),
    (450, 1200, "floor center"),
    (450, 100, "ceiling area"),
    (50, 800, "left doorway area"),
    (850, 800, "right doorway area"),
]
print("\n=== Point brightness/HSV samples ===")
for px, py, label in points:
    if 0 <= px < w and 0 <= py < h:
        g = int(gray[py, px])
        hue = int(hsv[py, px, 0])
        sat = int(hsv[py, px, 1])
        val = int(hsv[py, px, 2])
        print(f"  ({px},{py}) {label}: gray={g} H={hue} S={sat} V={val}")

# Profile horizontal brightness at different heights
print("\n=== Horizontal brightness profiles ===")
for row_pct in [0.15, 0.25, 0.35, 0.50, 0.65, 0.80]:
    row = int(h * row_pct)
    row_data = gray[row, :]
    # Find min, max, mean in segments
    segs = 10
    seg_w = w // segs
    vals = []
    for s in range(segs):
        x0 = s * seg_w
        x1 = min((s + 1) * seg_w, w)
        vals.append(f"{float(row_data[x0:x1].mean()):.0f}")
    print(f"  row={row}({row_pct:.0%}): {' | '.join(vals)}")

# Look at vertical edges (door frame sides)
print("\n=== Vertical edge analysis (Sobel X) ===")
sobel_x = cv2.Sobel(gray, cv2.CV_64F, 1, 0, ksize=5)
abs_sx = np.abs(sobel_x)

# Find columns with strong vertical edges
col_edge_sum = abs_sx.sum(axis=0)
top_cols = np.argsort(col_edge_sum)[-20:]
top_cols.sort()
print(f"  Top 20 columns by vertical edge strength: {list(top_cols)}")

# Find strong vertical edge lines using HoughLinesP on Sobel output
_, strong = cv2.threshold(np.uint8(np.clip(abs_sx, 0, 255)), 50, 255, cv2.THRESH_BINARY)
lines = cv2.HoughLinesP(strong, 1, np.pi/180, 80, minLineLength=int(h*0.15), maxLineGap=30)
if lines is not None:
    print(f"\n  Found {len(lines)} Hough lines")
    # Filter for near-vertical lines
    vert_lines = []
    for line in lines:
        x1, y1, x2, y2 = line[0]
        angle = abs(np.arctan2(y2-y1, x2-x1) * 180 / np.pi)
        if angle > 70:  # near vertical
            length = np.sqrt((x2-x1)**2 + (y2-y1)**2)
            vert_lines.append((x1, y1, x2, y2, length, angle))
    vert_lines.sort(key=lambda l: l[4], reverse=True)
    print(f"  Near-vertical lines (>70 deg): {len(vert_lines)}")
    for vl in vert_lines[:15]:
        x1, y1, x2, y2, length, angle = vl
        print(f"    ({x1},{y1})->({x2},{y2}) len={length:.0f} angle={angle:.1f}")
else:
    print("  No Hough lines found")

# Now check what the floor detection gives us
from app.services.room_analyser import RoomAnalyser
ra = RoomAnalyser()
floor_mask, floor_box = ra._detect_floor(img, h, w)
print(f"\n=== Floor detection ===")
print(f"  Floor box: x={floor_box.x} y={floor_box.y} w={floor_box.w} h={floor_box.h}")
print(f"  Floor top: y={floor_box.y} ({floor_box.y/h*100:.1f}%)")
