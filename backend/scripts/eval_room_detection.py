"""Record what the room-detection stages report for a set of photos."""

from __future__ import annotations

import argparse
import inspect
import json
import statistics
import sys
import time
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.cv import scene_elements, scene_parse  # noqa: E402
from app.services.object_detector import ObjectDetector  # noqa: E402
from app.services.room_analyser import RegionBox, RoomAnalyser, append_legend  # noqa: E402

MAX_WIDTH = 1280  # what ImageProcessor.process resizes to


def _load(path: Path) -> np.ndarray | None:
    image = cv2.imdecode(np.fromfile(str(path), np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        return None
    h, w = image.shape[:2]
    if w > MAX_WIDTH:
        image = cv2.resize(image, (MAX_WIDTH, int(h * MAX_WIDTH / w)), interpolation=cv2.INTER_AREA)
    return image


def run(paths: list[Path], overlay_dir: Path | None) -> dict:
    detector = ObjectDetector(model_name="yolov8n-seg.pt")
    parser = scene_parse.SceneParser()
    analyser = RoomAnalyser()
    takes_semantic = "semantic" in inspect.signature(analyser.analyse).parameters

    # Warm-up so model loading does not count against the first photo.
    warm = np.full((480, 640, 3), 127, np.uint8)
    detector.detect(warm)
    parser.parse(warm)

    rows = []
    for path in paths:
        image = _load(path)
        if image is None:
            rows.append({"image": path.name, "error": "undecodable"})
            continue
        t0 = time.perf_counter()
        _, result = detector.detect(image)
        objs = result.detected
        t_yolo = time.perf_counter() - t0

        t0 = time.perf_counter()
        seg, conf = parser.parse_scored(image)
        t_seg = time.perf_counter() - t0

        kwargs = {}
        semantic = None
        t_elem = 0.0
        if takes_semantic:
            t0 = time.perf_counter()
            semantic = scene_elements.extract_elements(seg, parser.id2label, conf)
            t_elem = time.perf_counter() - t0
            kwargs["semantic"] = semantic

        t0 = time.perf_counter()
        annotated, regions = analyser.analyse(
            image,
            [RegionBox(x=o.x, y=o.y, w=o.w, h=o.h) for o in objs],
            object_polygons=[o.polygon for o in objs],
            object_labels=[o.label for o in objs] if takes_semantic else None,
            **kwargs,
        ) if takes_semantic else analyser.analyse(
            image,
            [RegionBox(x=o.x, y=o.y, w=o.w, h=o.h) for o in objs],
            object_polygons=[o.polygon for o in objs],
        )
        t_analyse = time.perf_counter() - t0

        row = {
            "image": path.name,
            "size": [int(image.shape[1]), int(image.shape[0])],
            "yolo_objects": [o.label for o in objs],
            "windows": len(regions.windows),
            "doors": len(regions.doors),
            "walls": len(regions.walls),
            "floor_source": getattr(regions, "floor_source", "classical/unknown"),
            "floor_pct": round(float((regions.floor_mask > 0).mean()) * 100, 1)
            if regions.floor_mask is not None else 0.0,
            "furniture": [
                [f.get("label"), f.get("source")]
                for f in getattr(regions, "furniture", [])
            ],
            "sources": getattr(regions, "sources", {}),
            "semantic_usable": bool(getattr(semantic, "usable", False)),
            "overlay_floor_vs_measurement_iou": None,
            "seconds": {
                "yolo": round(t_yolo, 3), "segformer": round(t_seg, 3),
                "elements": round(t_elem, 3), "analyser": round(t_analyse, 3),
                "total": round(t_yolo + t_seg + t_elem + t_analyse, 3),
            },
        }
        if overlay_dir is not None:
            overlay_dir.mkdir(parents=True, exist_ok=True)
            if takes_semantic:
                annotated = append_legend(annotated, regions.floor_estimated)
            cv2.imwrite(str(overlay_dir / f"{path.stem[:12]}.jpg"), annotated)
        rows.append(row)
        print(row["image"][:14], row["windows"], row["doors"], row["walls"],
              row["floor_source"], row["floor_pct"], row["seconds"]["total"], flush=True)
    return {"rows": rows}


def _summary(rows: list[dict]) -> dict:
    ok = [r for r in rows if "error" not in r]
    n = max(len(ok), 1)
    totals = [r["seconds"]["total"] for r in ok]
    return {
        "images": len(ok),
        "with_windows": sum(r["windows"] > 0 for r in ok),
        "with_doors": sum(r["doors"] > 0 for r in ok),
        "with_walls": sum(r["walls"] > 0 for r in ok),
        "windows_total": sum(r["windows"] for r in ok),
        "doors_total": sum(r["doors"] for r in ok),
        "floor_sources": {
            s: sum(r["floor_source"] == s for r in ok)
            for s in sorted({r["floor_source"] for r in ok})
        },
        "with_furniture_listed": sum(bool(r["furniture"]) for r in ok),
        "mean_seconds": round(sum(totals) / n, 3),
        "median_seconds": round(statistics.median(totals), 3) if totals else 0,
        "max_seconds": round(max(totals), 3) if totals else 0,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("images", nargs="*", type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--overlays", type=Path)
    ap.add_argument("--compare", nargs=2, type=Path)
    args = ap.parse_args()

    if args.compare:
        a, b = (json.loads(p.read_text()) for p in args.compare)
        print("before", json.dumps(_summary(a["rows"]), indent=1))
        print("after ", json.dumps(_summary(b["rows"]), indent=1))
        return
    data = run(args.images, args.overlays)
    data["summary"] = _summary(data["rows"])
    print(json.dumps(data["summary"], indent=1))
    if args.out:
        args.out.write_text(json.dumps(data, indent=1))


if __name__ == "__main__":
    main()
