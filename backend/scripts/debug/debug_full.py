"""Full pipeline test on ALL uploads."""
import cv2, sys
sys.path.insert(0, ".")
from app.services.room_analyser import RoomAnalyser
from app.services.object_detector import ObjectDetector
from pathlib import Path

analyser = RoomAnalyser()
detector = ObjectDetector()
upload_dir = Path("storage/uploads")

for f in sorted(upload_dir.iterdir()):
    img = cv2.imread(str(f))
    if img is None:
        continue
    # Room analysis
    annotated, regions = analyser.analyse(img)
    s = regions.summary()
    # YOLO objects
    _, obj_result = detector.detect(img)
    labels = [d.label for d in obj_result.detected]
    print(f"{f.name} ({img.shape[1]}x{img.shape[0]}):")
    print(f"  Floor={s['floor_detected']} Walls={s['wall_count']} Win={s['window_count']} "
          f"Doors={s['door_count']} Place={s['placeable_space_count']} Block={s['blocked_zone_count']}")
    print(f"  Objects({len(labels)}): {', '.join(labels) if labels else 'none'}")
