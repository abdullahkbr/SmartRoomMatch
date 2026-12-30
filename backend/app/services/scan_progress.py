"""scan_progress.py — which step of a room scan is running, for the scanner's progress bar."""

from __future__ import annotations

import re
import threading
import time
from typing import Final

#: Pipeline steps, in order. "queued" means waiting for an earlier scan to
#: finish (scans run one at a time); "done" and "failed" end a scan.
STAGES: Final[tuple[str, ...]] = (
    "queued",       # waiting for the scan before this one
    "validating",   # checking, saving and decoding the photo
    "detecting",    # markers and the furniture already in the room
    "mapping",      # floor, walls, empty spaces, measurements, camera
    "recommending", # ranking catalogue pieces and checking they fit
    "finishing",    # assembling the response
    "done",
)
FAILED: Final[str] = "failed"

#: How long a finished or abandoned scan's progress is kept, seconds.
TTL_SECONDS: Final[float] = 600.0
#: Upper bound on remembered scans, so ids sent by a client cannot pile up.
MAX_ENTRIES: Final[int] = 200
#: What a client-made id may look like (a UUID, or similar).
ID_PATTERN: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z0-9-]{8,64}$")


class ScanProgress:
    """Thread-safe stage store. Stages only move forward for a given id."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._items: dict[str, tuple[str, float]] = {}

    def set(self, progress_id: str | None, stage: str) -> None:
        """Record `stage` for a scan; ignored for an unknown stage or bad id,
        and never moves a scan backwards (a late report cannot undo a later one)."""
        if not progress_id or not ID_PATTERN.match(progress_id):
            return
        if stage != FAILED and stage not in STAGES:
            return
        now = time.monotonic()
        with self._lock:
            self._expire(now)
            current = self._items.get(progress_id)
            if current and not _is_forward(current[0], stage):
                return
            if progress_id not in self._items and len(self._items) >= MAX_ENTRIES:
                oldest = min(self._items, key=lambda k: self._items[k][1])
                del self._items[oldest]
            self._items[progress_id] = (stage, now)

    def get(self, progress_id: str) -> str | None:
        """The scan's current stage, or None when unknown (not started yet,
        expired, or never existed)."""
        with self._lock:
            self._expire(time.monotonic())
            item = self._items.get(progress_id)
            return item[0] if item else None

    def _expire(self, now: float) -> None:
        stale = [k for k, (_, t) in self._items.items() if now - t > TTL_SECONDS]
        for k in stale:
            del self._items[k]


def _is_forward(current: str, new: str) -> bool:
    """A finished scan stays finished; otherwise a stage may only advance
    (or fail)."""
    if current in ("done", FAILED):
        return False
    if new == FAILED:
        return True
    return STAGES.index(new) > STAGES.index(current)


#: The one store the API uses.
scan_progress = ScanProgress()
