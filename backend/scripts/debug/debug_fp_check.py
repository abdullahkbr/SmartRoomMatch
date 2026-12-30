"""Check why bedroom false positives pass validation."""
import cv2, sys, numpy as np
sys.path.insert(0, ".")

img = cv2.imread("storage/uploads/1132a5e6c73c43a4b06afc51df02ae6f_original.jpeg")
h, w = img.shape[:2]
gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
gray_blur = cv2.GaussianBlur(gray, (5, 5), 0)

fps = [
    ("FP0", 1370, 45, 147, 405),
    ("FP1", 1429, 225, 88, 225),
    ("FP2", 0, 348, 270, 390),
]

for label, x, y, dw, dh in fps:
    region = gray[y:y+dh, x:x+dw]
    region_hsv = hsv[y:y+dh, x:x+dw]
    region_blur = gray_blur[y:y+dh, x:x+dw]
    
    # Sobel edges inside the region
    sobel_x = cv2.Sobel(region, cv2.CV_64F, 1, 0, ksize=3)
    sobel_y = cv2.Sobel(region, cv2.CV_64F, 0, 1, ksize=3)
    edge_mag = np.sqrt(sobel_x**2 + sobel_y**2)
    
    # Check in horizontal strips (top, middle, bottom)
    third = dh // 3
    top_std = float(region_blur[:third, :].std())
    mid_std = float(region_blur[third:2*third, :].std())
    bot_std = float(region_blur[2*third:, :].std())
    
    print(f"\n{label} ({x},{y}) {dw}x{dh}:")
    print(f"  Overall: mean={region.mean():.0f} std={region.std():.1f}")
    print(f"  Blur std (top/mid/bot): {top_std:.1f} / {mid_std:.1f} / {bot_std:.1f}")
    print(f"  Edge magnitude mean: {edge_mag.mean():.1f}")
    print(f"  HSV: H={region_hsv[:,:,0].mean():.0f} S={region_hsv[:,:,1].mean():.0f} V={region_hsv[:,:,2].mean():.0f}")
    
    # Split into 4 horizontal strips and check uniformity of each
    strip_h = dh // 4
    for i in range(4):
        sy = i * strip_h
        ey = min((i+1) * strip_h, dh)
        strip = region_blur[sy:ey, :]
        print(f"  Strip[{i}] y={y+sy}-{y+ey}: mean={strip.mean():.0f} std={strip.std():.1f}")

# Also check the chair image false positives
print("\n\n=== Chair image (5b05e599) ===")
img2 = cv2.imread("storage/uploads/5b05e59915524f09982a411e2462abe0_original.jpg")
h2, w2 = img2.shape[:2]
gray2 = cv2.cvtColor(img2, cv2.COLOR_BGR2GRAY)
gray2_blur = cv2.GaussianBlur(gray2, (5, 5), 0)

fps2 = [
    ("FP0", 323, 1016, 135, 248),
    ("FP1", 569, 1001, 180, 265),
    ("FP2", 246, 624, 244, 343),
]
for label, x, y, dw, dh in fps2:
    region = gray2_blur[y:y+dh, x:x+dw]
    print(f"  {label} ({x},{y}) {dw}x{dh}: mean={region.mean():.0f} std={region.std():.1f}")

# Living room
print("\n=== Living room (425679d5) ===")
img3 = cv2.imread("storage/uploads/425679d5f31f43e1a96274503ce41173_original.jpg")
h3, w3 = img3.shape[:2]
gray3 = cv2.cvtColor(img3, cv2.COLOR_BGR2GRAY)
gray3_blur = cv2.GaussianBlur(gray3, (5, 5), 0)
# Door[0]: (969,31) 69x273 bottom=304/608 (50%)
region = gray3_blur[31:304, 969:1038]
print(f"  FP0 (969,31) 69x273: mean={region.mean():.0f} std={region.std():.1f}")
print(f"  Right edge: {969+69} vs image width {w3}")
