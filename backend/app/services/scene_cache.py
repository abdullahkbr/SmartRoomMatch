"""Recent scans, kept in memory so their occlusion can be recut."""

from __future__ import annotations

import threading
from collections import OrderedDict
from dataclasses import dataclass

import numpy as np

#: Scans held at once. Each is roughly 6 MB (photo, depth, floor mask) at the
#: pipeline's 1280 px working width, so this caps the cache near 50 MB.
MAX_SCANS = 8


@dataclass(frozen=True)
class SceneEntry:
    """What an occlusion recut needs from the original scan."""

    image_bgr: np.ndarray
    #: Relative inverse depth, stored as float16: occlusion only compares
    #: values, and half precision halves the memory.
    disparity: np.ndarray
    floor_mask: np.ndarray | None


class SceneCache:
    """A small, thread-safe, least-recently-used store of scans by upload id."""

    def __init__(self, max_scans: int = MAX_SCANS) -> None:
        self._entries: OrderedDict[str, SceneEntry] = OrderedDict()
        self._max = max(1, int(max_scans))
        self._lock = threading.Lock()

    def put(
        self,
        upload_id: str,
        image_bgr: np.ndarray,
        disparity: np.ndarray,
        floor_mask: np.ndarray | None,
    ) -> None:
        entry = SceneEntry(
            image_bgr=image_bgr,
            disparity=np.asarray(disparity, dtype=np.float16),
            floor_mask=floor_mask,
        )
        with self._lock:
            self._entries[upload_id] = entry
            self._entries.move_to_end(upload_id)
            while len(self._entries) > self._max:
                self._entries.popitem(last=False)

    def get(self, upload_id: str) -> SceneEntry | None:
        with self._lock:
            entry = self._entries.get(upload_id)
            if entry is not None:
                self._entries.move_to_end(upload_id)
            return entry

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)
