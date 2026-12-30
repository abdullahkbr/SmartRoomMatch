"""Test door detection approaches on hallway image."""
import cv2, sys, numpy as np
sys.path.insert(0, ".")

img = cv2.imread("storage/uploads/19954696efa2427d91a045f527187a2c_original.jpeg")
h, w = img.shape[:2]
print(f"Image: {w}x{h}")
gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

# Approach 1: Adaptive threshold to find uniform regions
adaptive = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, 
                                  cv2.THRESH_BINARY, 51, 5)
# Invert to get dark regions (door is darker than wall)
inv = cv2.bitwise_not(adaptive)
k = cv2.getStructuringElement(cv2.MORPH_RECT, (10, 15))
inv = cv2.morphologyEx(inv, cv2.MORPH_CLOSE, k)
inv = cv2.morphologyEx(inv, cv2.MORPH_OPEN, k)

contours, _ = cv2.findContours(inv, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
print(f"\n=== Adaptive threshold (dark regions) - {len(contours)} contours ===")
for cnt in sorted(contours, key=cv2.contourArea, reverse=True)[:10]:
    area = cv2.contourArea(cnt)
    x, y, bw, bh = cv2.boundingRect(cnt)
    aspect = bh / max(bw, 1)
    rect = area / (bw * bh) if bw * bh > 0 else 0
    pct = area / (h * w) * 100
    region_mean = float(gray[y:y+bh, x:x+bw].mean())
    
    reasons = []
    if area < h * w * 0.01: reasons.append(f"small={pct:.1f}%")
    if not (1.4 < aspect < 4.5): reasons.append(f"aspect={aspect:.2f}")
    if bh < h * 0.20: reasons.append(f"short={bh/h*100:.0f}%")
    if bw > w * 0.25: reasons.append(f"wide={bw/w*100:.0f}%")
    if y < h * 0.03: reasons.append("top")
    if (y + bh) < h * 0.50: reasons.append(f"bot={((y+bh)/h*100):.0f}%")
    if rect < 0.40: reasons.append(f"irreg={rect:.2f}")
    
    status = "PASS" if not reasons else f"FAIL({', '.join(reasons)})"
    print(f"  area={area}({pct:.1f}%) ({x},{y}) {bw}x{bh} h/w={aspect:.2f} rect={rect:.2f} gray={region_mean:.0f} -> {status}")

# Approach 2: Simple binary threshold at midpoint between wall and door brightness
# Wall is ~149, door is ~77. Midpoint ~113
_, binary = cv2.threshold(gray, 113, 255, cv2.THRESH_BINARY_INV)  # dark regions
k2 = cv2.getStructuringElement(cv2.MORPH_RECT, (10, 20))
binary = cv2.morphologyEx(binary, cv2.MORPH_CLOSE, k2)
k_open = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
binary = cv2.morphologyEx(binary, cv2.MORPH_OPEN, k_open)

contours2, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
print(f"\n=== Binary threshold (<113) - {len(contours2)} contours ===")
for cnt in sorted(contours2, key=cv2.contourArea, reverse=True)[:10]:
    area = cv2.contourArea(cnt)
    x, y, bw, bh = cv2.boundingRect(cnt)
    aspect = bh / max(bw, 1)
    rect = area / (bw * bh) if bw * bh > 0 else 0
    pct = area / (h * w) * 100
    
    reasons = []
    if area < h * w * 0.01: reasons.append(f"small={pct:.1f}%")
    if not (1.4 < aspect < 4.5): reasons.append(f"aspect={aspect:.2f}")
    if bh < h * 0.20: reasons.append(f"short={bh/h*100:.0f}%")
    if bw > w * 0.25: reasons.append(f"wide={bw/w*100:.0f}%")
    if y < h * 0.03: reasons.append("top")
    if (y + bh) < h * 0.50: reasons.append(f"bot={((y+bh)/h*100):.0f}%")
    if rect < 0.40: reasons.append(f"irreg={rect:.2f}")
    
    status = "PASS" if not reasons else f"FAIL({', '.join(reasons)})"
    print(f"  area={area}({pct:.1f}%) ({x},{y}) {bw}x{bh} h/w={aspect:.2f} rect={rect:.2f} -> {status}")

# Approach 3: Otsu threshold
otsu_thresh, otsu_binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
print(f"\nOtsu threshold: {otsu_thresh}")
inv_otsu = cv2.bitwise_not(otsu_binary)
k3 = cv2.getStructuringElement(cv2.MORPH_RECT, (10, 20))
inv_otsu = cv2.morphologyEx(inv_otsu, cv2.MORPH_CLOSE, k3)
inv_otsu = cv2.morphologyEx(inv_otsu, cv2.MORPH_OPEN, k_open)

contours3, _ = cv2.findContours(inv_otsu, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
print(f"=== Otsu (dark regions) - {len(contours3)} contours ===")
for cnt in sorted(contours3, key=cv2.contourArea, reverse=True)[:10]:
    area = cv2.contourArea(cnt)
    x, y, bw, bh = cv2.boundingRect(cnt)
    aspect = bh / max(bw, 1)
    rect = area / (bw * bh) if bw * bh > 0 else 0
    pct = area / (h * w) * 100
    
    reasons = []
    if area < h * w * 0.01: reasons.append(f"small={pct:.1f}%")
    if not (1.4 < aspect < 4.5): reasons.append(f"aspect={aspect:.2f}")
    if bh < h * 0.20: reasons.append(f"short={bh/h*100:.0f}%")
    if bw > w * 0.25: reasons.append(f"wide={bw/w*100:.0f}%")
    if y < h * 0.03: reasons.append("top")
    if (y + bh) < h * 0.50: reasons.append(f"bot={((y+bh)/h*100):.0f}%")
    if rect < 0.40: reasons.append(f"irreg={rect:.2f}")
    
    status = "PASS" if not reasons else f"FAIL({', '.join(reasons)})"
    print(f"  area={area}({pct:.1f}%) ({x},{y}) {bw}x{bh} h/w={aspect:.2f} rect={rect:.2f} -> {status}")
