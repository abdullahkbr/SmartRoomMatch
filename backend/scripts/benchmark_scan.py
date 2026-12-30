"""Time one room scan against a RUNNING backend, stage by stage."""

from __future__ import annotations

import argparse
import threading
import time
import uuid
from pathlib import Path

import httpx


def one_run(base: str, photo: Path, category: str | None) -> dict:
    progress_id = uuid.uuid4().hex
    seen: list[tuple[str, float]] = []
    stop = threading.Event()

    def poll() -> None:
        with httpx.Client(timeout=5) as client:
            while not stop.is_set():
                try:
                    stage = client.get(f"{base}/api/upload/progress/{progress_id}").json().get("stage")
                except Exception:
                    stage = None
                if stage and (not seen or seen[-1][0] != stage):
                    seen.append((stage, time.perf_counter()))
                time.sleep(0.1)

    thread = threading.Thread(target=poll, daemon=True)
    thread.start()
    started = time.perf_counter()
    data = {"progress_id": progress_id}
    if category:
        data["category"] = category
    with httpx.Client(timeout=1800) as client:
        response = client.post(
            f"{base}/api/upload", data=data,
            files={"file": (photo.name, photo.read_bytes(), "image/jpeg")},
        )
    total = time.perf_counter() - started
    stop.set()
    thread.join(timeout=1)

    stages = {}
    for i, (name, at) in enumerate(seen):
        end = seen[i + 1][1] if i + 1 < len(seen) else started + total
        stages[name] = round(end - at, 2)
    body = response.json() if response.headers.get("content-type", "").startswith("application/json") else {}
    sa = body.get("scene_analysis") or {}
    return {
        "status": response.status_code, "total_s": round(total, 2), "stages_s": stages,
        "recommendations": len(sa.get("recommendations") or []),
        "has_pose": bool(sa.get("camera_pose")), "has_free_space": bool(sa.get("free_space")),
        "zones": len(sa.get("zones") or []), "occlusion": bool(sa.get("occlusion_url")),
        "processed_image": body.get("processed_image_url"),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("photo", type=Path)
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--category")
    ap.add_argument("--runs", type=int, default=3)
    args = ap.parse_args()
    for i in range(args.runs):
        print(f"run {i + 1}:", one_run(args.base, args.photo, args.category), flush=True)


if __name__ == "__main__":
    main()
