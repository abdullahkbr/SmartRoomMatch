"""Debug window and door detection on hallway images with known doors."""
import cv2, sys, numpy as np
sys.path.insert(0, ".")
from pathlib import Path

def debug_windows(image, h, w, name):
    """Trace every step of window detection."""
    print(f"\n=== WINDOWS: {name} ({w}x{h}) ===")
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    otsu_thresh, _ = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    window_thresh = max(int(otsu_thresh * 1.10), 175)
    print(f"  Otsu threshold: {otsu_thresh}, Window threshold: {window_thresh}")
    
    _, bright = cv2.threshold(gray, window_thresh, 255, cv2.THRESH_BINARY)
    bright[int(h * 0.80):, :] = 0
    k = cv2.getStructuringElement(cv2.MORPH_RECT, (10, 10))
    bright = cv2.morphologyEx(bright, cv2.MORPH_CLOSE, k)
    bright = cv2.morphologyEx(bright, cv2.MORPH_OPEN, k)
    
    contours, _ = cv2.findContours(bright, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    print(f"  Bright contours found: {len(contours)}")
    
    for i, cnt in enumerate(sorted(contours, key=cv2.contourArea, reverse=True)[:10]):
        area = cv2.contourArea(cnt)
        x, y, bw, bh = cv2.boundingRect(cnt)
        aspect = bw / max(bh, 1)
        rect_area = bw * bh
        rect_ratio = area / rect_area if rect_area > 0 else 0
        region = image[y:y+bh, x:x+bw]
        color_std = float(region.std())
        gray_region = gray[y:y+bh, x:x+bw]
        brightness_range = int(gray_region.max()) - int(gray_region.min())
        area_pct = area / (h * w) * 100
        
        # Check each filter
        reasons = []
        if area < h * w * 0.005: reasons.append("too_small")
        if area > h * w * 0.35: reasons.append("too_large")
        if not (0.20 < aspect < 8.0): reasons.append(f"aspect={aspect:.2f}")
        if rect_ratio < 0.55: reasons.append(f"irregular={rect_ratio:.2f}")
        if color_std > 50: reasons.append(f"colorful={color_std:.1f}")
        if brightness_range > 120 and color_std > 30: reasons.append(f"bright_var")
        
        status = "PASS" if not reasons else f"FAIL({', '.join(reasons)})"
        print(f"  [{i}] area={area}({area_pct:.1f}%) pos=({x},{y},{bw}x{bh}) "
              f"aspect={aspect:.2f} rect={rect_ratio:.2f} std={color_std:.1f} "
              f"brange={brightness_range} -> {status}")


def debug_doors(image, h, w, name):
    """Trace every step of door detection."""
    print(f"\n=== DOORS: {name} ({w}x{h}) ===")
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, 30, 120)
    
    k_edge = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 8))
    edges = cv2.dilate(edges, k_edge, iterations=1)
    k_close = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 15))
    closed = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, k_close)
    
    contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    print(f"  Edge contours found: {len(contours)}")
    
    # Also try with relaxed params
    edges2 = cv2.Canny(gray, 20, 80)
    k_edge2 = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 12))
    edges2 = cv2.dilate(edges2, k_edge2, iterations=2)
    k_close2 = cv2.getStructuringElement(cv2.MORPH_RECT, (10, 25))
    closed2 = cv2.morphologyEx(edges2, cv2.MORPH_CLOSE, k_close2)
    contours2, _ = cv2.findContours(closed2, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    print(f"  Relaxed contours found: {len(contours2)}")
    
    for label, cnts in [("original", contours), ("relaxed", contours2)]:
        candidates = sorted(cnts, key=cv2.contourArea, reverse=True)[:15]
        print(f"  --- {label} top candidates ---")
        for i, cnt in enumerate(candidates):
            area = cv2.contourArea(cnt)
            x, y, bw, bh = cv2.boundingRect(cnt)
            aspect_h = bh / max(bw, 1)
            rect_area = bw * bh
            rect_ratio = area / rect_area if rect_area > 0 else 0
            door_bottom = y + bh
            
            region = image[y:y+bh, x:x+bw]
            color_std = float(region.std())
            hsv = cv2.cvtColor(region, cv2.COLOR_BGR2HSV)
            avg_brightness = float(hsv[:, :, 2].mean())
            area_pct = area / (h * w) * 100
            
            reasons = []
            if area < h * w * 0.015: reasons.append(f"too_small={area_pct:.1f}%")
            if area > h * w * 0.20: reasons.append("too_large")
            if not (1.3 < aspect_h < 4.0): reasons.append(f"aspect={aspect_h:.2f}")
            if bh < h * 0.20: reasons.append(f"short={bh/h*100:.0f}%")
            if bw > w * 0.25: reasons.append(f"wide={bw/w*100:.0f}%")
            if rect_ratio < 0.45: reasons.append(f"irregular={rect_ratio:.2f}")
            if color_std < 8 and avg_brightness > 200: reasons.append("too_bright")
            if door_bottom < h * 0.50: reasons.append(f"high_bottom={door_bottom/h*100:.0f}%")
            
            status = "PASS" if not reasons else f"FAIL({', '.join(reasons)})"
            print(f"    [{i}] area={area}({area_pct:.1f}%) pos=({x},{y},{bw}x{bh}) "
                  f"h/w={aspect_h:.2f} rect={rect_ratio:.2f} bottom={door_bottom/h*100:.0f}% "
                  f"std={color_std:.1f} bright={avg_brightness:.0f} -> {status}")

upload_dir = Path("storage/uploads")
# Test on hallway images with doors
test_files = [
    "19954696efa2427d91a045f527187a2c_original.jpeg",
    "aac73229fb4d4598bec9a0fa16d4ecfd_original.jpeg",
    "5b05e59915524f09982a411e2462abe0_original.jpg",
    "1132a5e6c73c43a4b06afc51df02ae6f_original.jpeg",
    "425679d5f31f43e1a96274503ce41173_original.jpg",
]

for fname in test_files:
    f = upload_dir / fname
    if not f.exists():
        continue
    img = cv2.imread(str(f))
    if img is None:
        continue
    h, w = img.shape[:2]
    debug_windows(img, h, w, fname)
    debug_doors(img, h, w, fname)
