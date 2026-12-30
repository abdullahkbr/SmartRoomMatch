"""Test sliding window door detection on hallway image."""
import cv2, sys, numpy as np
sys.path.insert(0, ".")

img = cv2.imread("storage/uploads/19954696efa2427d91a045f527187a2c_original.jpeg")
h, w = img.shape[:2]
print(f"Image: {w}x{h}")
gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
gray_blur = cv2.GaussianBlur(gray, (5, 5), 0)

candidates = []

# Try different door sizes
for door_w_pct in [0.08, 0.10, 0.12, 0.15, 0.18, 0.20, 0.22]:
    for door_h_pct in [0.25, 0.30, 0.35, 0.40, 0.45, 0.50]:
        dw = int(w * door_w_pct)
        dh = int(h * door_h_pct)
        if dw < 40 or dh < 100:
            continue
        aspect = dh / dw
        if not (1.4 < aspect < 4.5):
            continue
        
        # Scan positions
        step_x = max(dw // 3, 15)
        step_y = max(dh // 4, 20)
        
        for y in range(int(h * 0.05), int(h * 0.70), step_y):
            if y + dh > h:
                continue
            for x in range(0, w - dw + 1, step_x):
                # Get door region brightness
                door_region = gray_blur[y:y+dh, x:x+dw]
                door_mean = float(door_region.mean())
                door_std = float(door_region.std())
                
                # Must be reasonably uniform inside (door panel is uniform)
                if door_std > 40:
                    continue
                
                # Compare with surroundings (left, right, above)
                contrast_sum = 0
                contrast_count = 0
                
                # Above
                ay0 = max(0, y - dh // 5)
                if ay0 < y:
                    above = float(gray_blur[ay0:y, x:x+dw].mean())
                    contrast_sum += abs(door_mean - above)
                    contrast_count += 1
                
                # Left
                lx1 = max(0, x - dw // 3)
                if lx1 < x:
                    left = float(gray_blur[y:y+dh, lx1:x].mean())
                    contrast_sum += abs(door_mean - left)
                    contrast_count += 1
                
                # Right
                rx0 = min(w, x + dw)
                rx1 = min(w, rx0 + dw // 3)
                if rx0 < rx1:
                    right = float(gray_blur[y:y+dh, rx0:rx1].mean())
                    contrast_sum += abs(door_mean - right)
                    contrast_count += 1
                
                if contrast_count == 0:
                    continue
                avg_contrast = contrast_sum / contrast_count
                
                # Must have significant contrast with surroundings
                if avg_contrast < 15:
                    continue
                
                # Score
                score = (
                    avg_contrast / 10  # more contrast = better
                    + (1 - door_std / 40) * 3  # more uniform = better
                    + aspect / 4.5 * 2  # taller ratio = better
                    + ((y + dh) / h) * 2  # lower bottom = better
                )
                candidates.append((x, y, dw, dh, score, avg_contrast, door_mean, door_std))

print(f"Total candidates: {len(candidates)}")

# Sort by score and show top 20
candidates.sort(key=lambda c: c[4], reverse=True)
print("\nTop 20 candidates:")
for i, (x, y, dw, dh, score, contrast, mean, std) in enumerate(candidates[:20]):
    print(f"  [{i}] ({x},{y}) {dw}x{dh} aspect={dh/dw:.2f} score={score:.2f} "
          f"contrast={contrast:.1f} mean={mean:.0f} std={std:.1f} "
          f"bottom={y+dh}/{h} ({(y+dh)/h*100:.0f}%)")

# Show best non-overlapping results using NMS
print("\nBest non-overlapping doors (NMS):")
kept = []
for x, y, dw, dh, score, contrast, mean, std in candidates:
    overlap = False
    for kx, ky, kw, kh in kept:
        ix1 = max(x, kx)
        iy1 = max(y, ky)
        ix2 = min(x + dw, kx + kw)
        iy2 = min(y + dh, ky + kh)
        if ix2 > ix1 and iy2 > iy1:
            inter = (ix2 - ix1) * (iy2 - iy1)
            union = dw * dh + kw * kh - inter
            if union > 0 and inter / union > 0.3:
                overlap = True
                break
    if not overlap:
        kept.append((x, y, dw, dh))
        print(f"  ({x},{y}) {dw}x{dh} score={score:.2f} contrast={contrast:.1f} mean={mean:.0f}")
    if len(kept) >= 3:
        break
