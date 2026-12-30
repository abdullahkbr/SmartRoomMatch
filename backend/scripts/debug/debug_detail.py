"""Quick test with detailed region info."""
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
    annotated, regions = analyser.analyse(img)
    s = regions.summary()
    _, obj_result = detector.detect(img)
    labels = [d.label for d in obj_result.detected]
    
    print(f"\n{f.name} ({img.shape[1]}x{img.shape[0]}):")
    print(f"  Floor={s['floor_detected']} Walls={s['wall_count']} Win={s['window_count']} "
          f"Doors={s['door_count']} Place={s['placeable_space_count']} Block={s['blocked_zone_count']}")
    
    # Print window positions
    for i, win in enumerate(s['windows']):
        print(f"  Win[{i}]: ({win['x']},{win['y']}) {win['w']}x{win['h']} "
              f"center_y={win['y']+win['h']//2}/{img.shape[0]} "
              f"({(win['y']+win['h']//2)/img.shape[0]*100:.0f}%)")
    
    # Print door positions
    for i, door in enumerate(s['doors']):
        print(f"  Door[{i}]: ({door['x']},{door['y']}) {door['w']}x{door['h']} "
              f"bottom={door['y']+door['h']}/{img.shape[0]} "
              f"({(door['y']+door['h'])/img.shape[0]*100:.0f}%)")
    
    print(f"  Objects({len(labels)}): {', '.join(labels) if labels else 'none'}")
