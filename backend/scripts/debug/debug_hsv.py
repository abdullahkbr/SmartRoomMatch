"""Check HSV values in the hallway door region."""
import cv2, sys, numpy as np
from pathlib import Path
sys.path.insert(0, ".")

# Load hallway image
img = cv2.imread("storage/uploads/19954696efa2427d91a045f527187a2c_original.jpeg")
h, w = img.shape[:2]
print(f"Image: {w}x{h}")
hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

# Brown door is approximately at center of image
# Let's check a grid of positions
print("\n=== Scanning for door-like brown regions ===")
for ry in [0.2, 0.25, 0.3, 0.35, 0.4, 0.45, 0.5, 0.55, 0.6]:
    for rx in [0.2, 0.3, 0.4, 0.5, 0.6, 0.7]:
        y_pos = int(h * ry)
        x_pos = int(w * rx)
        # Sample 20x20 patch
        y0, y1 = max(0, y_pos-10), min(h, y_pos+10)
        x0, x1 = max(0, x_pos-10), min(w, x_pos+10)
        patch_hsv = hsv[y0:y1, x0:x1]
        patch_gray = gray[y0:y1, x0:x1]
        avg_h = float(patch_hsv[:,:,0].mean())
        avg_s = float(patch_hsv[:,:,1].mean())
        avg_v = float(patch_hsv[:,:,2].mean())
        avg_g = float(patch_gray.mean())
        # Mark interesting door-like colors
        marker = ""
        if 8 <= avg_h <= 35 and avg_s > 25:
            marker = " <-- WOOD TONE"
        elif avg_s < 30 and avg_v > 150:
            marker = " <-- NEUTRAL/BRIGHT"
        print(f"  ({rx:.1f},{ry:.1f}) -> ({x_pos},{y_pos}): H={avg_h:.0f} S={avg_s:.0f} V={avg_v:.0f} gray={avg_g:.0f}{marker}")

# Check specific door region (brown double door at center, about 40-60% x, 25-55% y)
print("\n=== Door region (center, 40-60% x, 25-55% y) ===")
door_y0, door_y1 = int(h*0.25), int(h*0.55)
door_x0, door_x1 = int(w*0.40), int(w*0.60)
door_hsv = hsv[door_y0:door_y1, door_x0:door_x1]
door_gray = gray[door_y0:door_y1, door_x0:door_x1]
print(f"Region: ({door_x0},{door_y0}) to ({door_x1},{door_y1}) = {door_x1-door_x0}x{door_y1-door_y0}")
print(f"HSV: H={float(door_hsv[:,:,0].mean()):.1f} S={float(door_hsv[:,:,1].mean()):.1f} V={float(door_hsv[:,:,2].mean()):.1f}")
print(f"Gray mean: {float(door_gray.mean()):.1f}")
print(f"HSV range: H=[{float(door_hsv[:,:,0].min()):.0f}-{float(door_hsv[:,:,0].max()):.0f}] "
      f"S=[{float(door_hsv[:,:,1].min()):.0f}-{float(door_hsv[:,:,1].max()):.0f}] "
      f"V=[{float(door_hsv[:,:,2].min()):.0f}-{float(door_hsv[:,:,2].max()):.0f}]")

# Check what the wood_mask catches
wood_mask = cv2.inRange(hsv, (8, 25, 40), (35, 200, 200))
wood_in_door = wood_mask[door_y0:door_y1, door_x0:door_x1]
total_pixels = wood_in_door.shape[0] * wood_in_door.shape[1]
wood_pixels = int(np.sum(wood_in_door > 0))
print(f"Wood mask: {wood_pixels}/{total_pixels} pixels ({wood_pixels/total_pixels*100:.1f}%)")

# Also check wider range
wood_wide = cv2.inRange(hsv, (5, 15, 30), (40, 255, 220))
wood_wide_door = wood_wide[door_y0:door_y1, door_x0:door_x1]
wood_wide_pixels = int(np.sum(wood_wide_door > 0))
print(f"Wide wood mask: {wood_wide_pixels}/{total_pixels} pixels ({wood_wide_pixels/total_pixels*100:.1f}%)")

# Check wall region above door for contrast
wall_y0, wall_y1 = int(h*0.10), int(h*0.25)
wall_gray = gray[wall_y0:wall_y1, door_x0:door_x1]
print(f"\nWall above door: gray={float(wall_gray.mean()):.1f}")
print(f"Door region: gray={float(door_gray.mean()):.1f}")
print(f"Contrast: {abs(float(wall_gray.mean()) - float(door_gray.mean())):.1f}")
