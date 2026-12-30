"""Test room analysis (floor, walls, windows, doors, placeable, blocked) on existing uploads."""
import cv2
import sys
sys.path.insert(0, ".")
from app.services.room_analyser import RoomAnalyser
from pathlib import Path

analyser = RoomAnalyser()
upload_dir = Path("storage/uploads")

for f in sorted(upload_dir.iterdir())[:5]:
    img = cv2.imread(str(f))
    if img is None:
        continue
    annotated, regions = analyser.analyse(img)
    s = regions.summary()
    print(f"\n{f.name} ({img.shape[1]}x{img.shape[0]}):")
    print(f"  Floor:      {'YES' if s['floor_detected'] else 'NO'}")
    print(f"  Walls:      {s['wall_count']}")
    print(f"  Windows:    {s['window_count']}")
    print(f"  Doors:      {s['door_count']}")
    print(f"  Placeable:  {s['placeable_space_count']}")
    print(f"  Blocked:    {s['blocked_zone_count']}")
