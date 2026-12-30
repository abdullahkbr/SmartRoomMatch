"""Occlusion refresh: recutting what stands in front of a piece after it moves."""

import numpy as np
import pytest

from app.config import Settings
from app.services.aruco_detector import ArucoDetector
from app.services.image_processor import ImageProcessor
from app.services.image_validator import ImageValidator
from app.services.scene_cache import SceneCache

UPLOAD_ID = "0123456789abcdef0123456789abcdef"
HEIGHT, WIDTH = 200, 300


@pytest.fixture
def processor(tmp_path) -> ImageProcessor:
    settings = Settings(UPLOAD_DIR=str(tmp_path / "up"), PROCESSED_DIR=str(tmp_path / "out"))
    return ImageProcessor(
        settings=settings,
        validator=ImageValidator(settings),
        aruco_detector=ArucoDetector(),
    )


def _scene() -> tuple[np.ndarray, np.ndarray]:
    image = np.full((HEIGHT, WIDTH, 3), 128, dtype=np.uint8)
    disparity = np.zeros((HEIGHT, WIDTH), dtype=np.float32)
    disparity[:, : WIDTH // 2] = 1.0      # larger disparity = nearer
    return image, disparity


class TestSceneCache:
    def test_evicts_the_least_recently_used(self):
        cache = SceneCache(max_scans=2)
        image, disparity = _scene()
        cache.put("a", image, disparity, None)
        cache.put("b", image, disparity, None)
        cache.get("a")                        # "b" is now the oldest
        cache.put("c", image, disparity, None)
        assert cache.get("b") is None
        assert cache.get("a") is not None and cache.get("c") is not None
        assert len(cache) == 2

    def test_stores_depth_at_half_precision(self):
        cache = SceneCache()
        image, disparity = _scene()
        cache.put("a", image, disparity, None)
        assert cache.get("a").disparity.dtype == np.float16


class TestRefreshOcclusion:
    def test_unknown_scan_has_nothing_to_recut(self, processor):
        assert processor.refresh_occlusion(UPLOAD_ID, (10, 10)) is None

    def test_piece_behind_the_near_half_is_covered(self, processor):
        image, disparity = _scene()
        processor._scenes.put(UPLOAD_ID, image, disparity, None)

        url = processor.refresh_occlusion(UPLOAD_ID, (WIDTH * 0.8, HEIGHT / 2))
        assert url is not None
        path, _, version = url.partition("?v=")
        assert path == f"/processed/{UPLOAD_ID}_occlusion.png"
        assert version, "the URL must change with each recut or browsers cache it"
        assert (processor._processed_dir / f"{UPLOAD_ID}_occlusion.png").exists()

    def test_piece_in_front_of_everything_is_not_covered(self, processor):
        image, disparity = _scene()
        processor._scenes.put(UPLOAD_ID, image, disparity, None)
        assert processor.refresh_occlusion(UPLOAD_ID, (WIDTH * 0.2, HEIGHT / 2)) is None
