"""Scanner progress: the stage store and the upload's progress reporting."""

from __future__ import annotations

import threading

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.upload import get_image_processor, router
from app.core.exceptions import ImageQualityError
from app.services import scan_progress as sp
from app.services.aruco_detector import MarkerResult
from app.services.image_processor import ProcessingResult

PID = "test-0001-abcd"


# ── The store ──────────────────────────────────────────────────────────────

def test_stages_only_move_forward():
    store = sp.ScanProgress()
    store.set(PID, "mapping")
    store.set(PID, "detecting")           # a late report must not go back
    assert store.get(PID) == "mapping"
    store.set(PID, "recommending")
    assert store.get(PID) == "recommending"


def test_done_and_failed_are_final():
    store = sp.ScanProgress()
    store.set(PID, "done")
    store.set(PID, sp.FAILED)
    assert store.get(PID) == "done"
    other = "test-0002-abcd"
    store.set(other, "validating")
    store.set(other, sp.FAILED)
    store.set(other, "recommending")
    assert store.get(other) == sp.FAILED


def test_bad_ids_and_unknown_stages_are_ignored():
    store = sp.ScanProgress()
    for bad in [None, "", "short", "has spaces in it", "x" * 65, "../../etc/passwd"]:
        store.set(bad, "validating")
    store.set(PID, "not-a-stage")
    assert store.get(PID) is None
    assert store._items == {}


def test_entries_expire(monkeypatch):
    store = sp.ScanProgress()
    now = [1000.0]
    monkeypatch.setattr(sp.time, "monotonic", lambda: now[0])
    store.set(PID, "validating")
    now[0] += sp.TTL_SECONDS + 1
    assert store.get(PID) is None


def test_store_is_bounded(monkeypatch):
    store = sp.ScanProgress()
    monkeypatch.setattr(sp, "MAX_ENTRIES", 3)
    for i in range(5):
        store.set(f"scan-id-{i:04d}", "validating")
    assert len(store._items) == 3
    assert store.get("scan-id-0004") == "validating"


# ── The endpoint ───────────────────────────────────────────────────────────

class FakeProcessor:
    """Walks the real stage names in order and records what a poll saw
    at each step, so the test can check the progress route mid-scan."""

    def __init__(self, fail: bool = False):
        self.fail = fail
        self.seen: list[str | None] = []

    def process(self, *, on_stage=None, **kwargs):
        for name in ("validating", "detecting", "mapping", "recommending"):
            on_stage(name)
            self.seen.append(sp.scan_progress.get(PID))
            if self.fail and name == "validating":
                raise ImageQualityError("Could not read this image.")
        return ProcessingResult(
            upload_id="u" * 32, filename="room.jpg", original_path="/uploads/x.jpg",
            processed_path="/processed/x.jpg", markers=MarkerResult(found=False, count=0),
            scene_analysis={}, file_size_bytes=4,
        )


@pytest.fixture
def client_for():
    def make(processor):
        app = FastAPI()
        app.include_router(router)
        app.dependency_overrides[get_image_processor] = lambda: processor
        return TestClient(app, raise_server_exceptions=False)
    return make


@pytest.fixture(autouse=True)
def fresh_store(monkeypatch):
    monkeypatch.setattr(sp.scan_progress, "_items", {})


def _upload(client, progress_id=PID):
    data = {"progress_id": progress_id} if progress_id else {}
    return client.post("/api/upload", files={"file": ("room.jpg", b"jpeg", "image/jpeg")}, data=data)


def test_successful_scan_reports_each_stage_then_done(client_for):
    proc = FakeProcessor()
    client = client_for(proc)
    res = _upload(client)
    assert res.status_code == 200
    assert res.json()["upload_id"] == "u" * 32           # response contract unchanged
    assert proc.seen == ["validating", "detecting", "mapping", "recommending"]
    poll = client.get(f"/api/upload/progress/{PID}").json()
    assert poll == {"stage": "done", "stages": list(sp.STAGES), "done": True, "failed": False}


def test_failed_scan_reports_failed(client_for):
    client = client_for(FakeProcessor(fail=True))
    res = _upload(client)
    assert res.status_code >= 400
    poll = client.get(f"/api/upload/progress/{PID}").json()
    assert poll["failed"] is True and poll["done"] is False


def test_upload_without_progress_id_still_works(client_for):
    client = client_for(FakeProcessor())
    assert _upload(client, progress_id=None).status_code == 200


def test_unknown_and_malformed_ids(client_for):
    client = client_for(FakeProcessor())
    assert client.get("/api/upload/progress/never-seen-0000").status_code == 404
    assert client.get("/api/upload/progress/bad id").status_code == 422
    assert _upload(client, progress_id="bad id!").status_code == 422


def test_two_scans_keep_separate_progress(client_for):
    client = client_for(FakeProcessor())
    _upload(client, progress_id="scan-aaaa-0001")
    sp.scan_progress.set("scan-bbbb-0002", "mapping")
    assert client.get("/api/upload/progress/scan-aaaa-0001").json()["stage"] == "done"
    assert client.get("/api/upload/progress/scan-bbbb-0002").json()["stage"] == "mapping"


def test_scans_run_one_at_a_time(client_for):
    """Moving the pipeline off the event loop must not run two scans at once."""
    active, peak = [0], [0]
    gate = threading.Lock()

    class Slow(FakeProcessor):
        def process(self, **kwargs):
            with gate:
                active[0] += 1
                peak[0] = max(peak[0], active[0])
            threading.Event().wait(0.05)
            with gate:
                active[0] -= 1
            return super().process(**kwargs)

    client = client_for(Slow())
    threads = [threading.Thread(target=_upload, args=(client, f"scan-par-{i:04d}")) for i in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert peak[0] == 1
