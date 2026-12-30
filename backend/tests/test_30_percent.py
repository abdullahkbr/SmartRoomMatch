"""Unit tests for the 30% milestone."""

import io
import numpy as np

import pytest
from PIL import Image

from app.config import Settings
from app.core.exceptions import (
    FileTooLargeError,
    ImageQualityError,
    UnsupportedFileTypeError,
)
from app.data.catalog import CATALOG, get_all_products, get_product_by_id, get_products_by_category
from app.services.image_validator import ImageValidator
from app.services.aruco_detector import ArucoDetector as MarkerDetector


# ── Fixtures ──────────────────────────────────────────────────────────────

def _settings() -> Settings:
    return Settings(MAX_UPLOAD_SIZE_MB=1)

def _make_jpeg(w: int = 400, h: int = 400) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), color=(120, 80, 60)).save(buf, format="JPEG")
    return buf.getvalue()

@pytest.fixture
def validator():
    return ImageValidator(_settings())


# ── ImageValidator tests ──────────────────────────────────────────────────

class TestImageValidator:

    def test_valid_jpeg_passes(self, validator):
        validator.validate(filename="room.jpg", content_type="image/jpeg", raw_bytes=_make_jpeg())

    def test_valid_png_passes(self, validator):
        buf = io.BytesIO()
        Image.new("RGB", (400, 400)).save(buf, format="PNG")
        validator.validate(filename="room.png", content_type="image/png", raw_bytes=buf.getvalue())

    def test_rejects_bad_content_type(self, validator):
        with pytest.raises(UnsupportedFileTypeError):
            validator.validate(filename="x.gif", content_type="image/gif", raw_bytes=_make_jpeg())

    def test_rejects_bad_extension(self, validator):
        with pytest.raises(UnsupportedFileTypeError):
            validator.validate(filename="x.bmp", content_type="image/jpeg", raw_bytes=_make_jpeg())

    def test_rejects_empty_file(self, validator):
        with pytest.raises(FileTooLargeError):
            validator.validate(filename="x.jpg", content_type="image/jpeg", raw_bytes=b"")

    def test_rejects_oversized_file(self, validator):
        big = b"0" * (2 * 1024 * 1024)  # 2 MB, limit is 1 MB
        with pytest.raises(FileTooLargeError):
            validator.validate(filename="x.jpg", content_type="image/jpeg", raw_bytes=big)

    def test_rejects_corrupt_bytes(self, validator):
        with pytest.raises(ImageQualityError):
            validator.validate(filename="x.jpg", content_type="image/jpeg", raw_bytes=b"notanimage")

    # There is no minimum resolution: the 200 px rule was removed on purpose
    # (commit 9fd96d7), and an image is refused only when it cannot be read.
    def test_accepts_small_but_readable_image(self, validator):
        tiny = _make_jpeg(w=50, h=50)
        validator.validate(filename="x.jpg", content_type="image/jpeg", raw_bytes=tiny)

    def test_rejects_unreadable_truncated_image(self, validator):
        header_only = _make_jpeg()[:40]
        with pytest.raises(ImageQualityError):
            validator.validate(filename="x.jpg", content_type="image/jpeg", raw_bytes=header_only)


# ── Static catalog tests ──────────────────────────────────────────────────

class TestCatalog:

    def test_catalog_is_not_empty(self):
        assert len(CATALOG) > 0

    def test_every_product_has_required_fields(self):
        for p in CATALOG:
            assert p.id, f"Product missing id: {p}"
            assert p.name, f"Product missing name: {p}"
            assert p.category, f"Product missing category: {p}"
            assert p.price > 0, f"Product has invalid price: {p}"
            assert p.image_url, f"Product missing image_url: {p}"

    def test_product_ids_are_unique(self):
        ids = [p.id for p in CATALOG]
        assert len(ids) == len(set(ids)), "Duplicate product IDs found"

    def test_get_all_products_returns_full_catalog(self):
        assert get_all_products() == list(CATALOG)

    def test_get_by_category_filters_correctly(self):
        living = get_products_by_category("Living Room")
        assert all(p.category == "Living Room" for p in living)
        assert len(living) > 0

    def test_get_by_category_unknown_returns_empty(self):
        assert get_products_by_category("Underwater") == []

    def test_get_by_id_returns_correct_product(self):
        first = CATALOG[0]
        found = get_product_by_id(first.id)
        assert found is not None
        assert found.id == first.id

    def test_get_by_id_unknown_returns_none(self):
        assert get_product_by_id("nonexistent-id-xyz") is None


# ── MarkerDetector tests (no real image needed for init) ─────────────────

class TestMarkerDetector:

    def test_instantiates_without_error(self):
        detector = MarkerDetector()
        assert detector is not None

    def test_detect_returns_no_markers_for_blank_image(self):
        import numpy as np
        detector = MarkerDetector()
        blank = np.zeros((480, 640, 3), dtype=np.uint8)
        annotated, result = detector.detect(blank)
        assert result.found is False
        assert result.count == 0
        assert result.ids == []
        assert annotated.shape == blank.shape


# ── RoomAnalyser tests ────────────────────────────────────────────────────

class TestRoomAnalyser:

    def _synthetic_room(self) -> np.ndarray:
        """640×480 synthetic image that mimics a simple room."""
        img = np.full((480, 640, 3), 110, dtype=np.uint8)     # mid-grey walls
        img[340:, :] = (188, 210, 230)                          # floor strip (beige)
        img[60:180, 220:420] = 250                              # bright window region
        return img

    def test_analyse_returns_annotated_and_regions(self):
        from app.services.room_analyser import RoomAnalyser
        analyser = RoomAnalyser()
        img = self._synthetic_room()
        annotated, regions = analyser.analyse(img)
        assert annotated.shape == img.shape
        assert regions is not None

    def test_floor_always_detected(self):
        from app.services.room_analyser import RoomAnalyser
        analyser = RoomAnalyser()
        _, regions = analyser.analyse(self._synthetic_room())
        # Floor detection always returns something (falls back to bottom 28%)
        assert regions.floor is not None

    def test_window_detected_in_bright_image(self):
        from app.services.room_analyser import RoomAnalyser
        analyser = RoomAnalyser()
        _, regions = analyser.analyse(self._synthetic_room())
        # The 250-brightness rectangle should be picked up as a window
        assert len(regions.windows) >= 1

    def test_blocked_zone_created_for_each_window(self):
        from app.services.room_analyser import RoomAnalyser
        analyser = RoomAnalyser()
        _, regions = analyser.analyse(self._synthetic_room())
        # Every detected window must produce at least one blocked zone below it
        assert len(regions.blocked_zones) >= len(regions.windows)

    def test_summary_keys_present(self):
        from app.services.room_analyser import RoomAnalyser
        analyser = RoomAnalyser()
        _, regions = analyser.analyse(self._synthetic_room())
        summary = regions.summary()
        for key in ("floor_detected", "wall_count", "window_count",
                    "placeable_space_count", "blocked_zone_count",
                    "floor", "walls", "windows", "placeable_spaces", "blocked_zones"):
            assert key in summary, f"Missing key in summary: {key}"

    def test_blank_image_does_not_crash(self):
        from app.services.room_analyser import RoomAnalyser
        analyser = RoomAnalyser()
        blank = np.zeros((480, 640, 3), dtype=np.uint8)
        annotated, regions = analyser.analyse(blank)
        assert annotated.shape == blank.shape
        assert regions is not None
