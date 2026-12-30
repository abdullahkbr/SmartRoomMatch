"""The shopper's stated room size as a hard filter on recommendations."""

from types import SimpleNamespace

from app.services.recommendation_service import fits_room


def _p(w, d, h):
    return SimpleNamespace(width_cm=w, depth_cm=d, height_cm=h)


ROOM = (3.0, 4.0, 2.7)            # metres: 3 m x 4 m, 2.7 m ceiling (products are cm)


def test_piece_that_fits_is_kept():
    assert fits_room(_p(220, 95, 80), ROOM)


def test_footprint_may_turn_either_way():
    # 350 cm long only fits along the 4 m wall.
    assert fits_room(_p(350, 100, 85), ROOM)
    assert fits_room(_p(100, 350, 85), ROOM)


def test_too_long_for_the_room_is_removed():
    assert not fits_room(_p(420, 100, 85), ROOM)       # longer than either wall


def test_too_deep_for_the_room_is_removed():
    # A U-sectional 343 x 320: the short side exceeds the 3 m width.
    assert not fits_room(_p(343, 320, 86), ROOM)


def test_taller_than_the_ceiling_is_removed():
    assert not fits_room(_p(200, 60, 280), ROOM)


def test_height_is_optional():
    assert fits_room(_p(200, 60, 280), (3.0, 4.0, None))


def test_unknown_size_is_not_ruled_out():
    assert fits_room(_p(None, None, None), ROOM)


# ── The upload endpoint: what reaches the pipeline ─────────────────────────

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.upload import get_image_processor, router as upload_router
from app.core.error_handlers import register_error_handlers
from app.core.exceptions import StorageError


class _Recorder:
    """Stands in for the image pipeline: records its arguments, then stops."""

    def __init__(self):
        self.kwargs = None

    def process(self, **kwargs):
        self.kwargs = kwargs
        raise StorageError("stop here")      # the test only needs the inputs


@pytest.fixture()
def client_and_recorder():
    app = FastAPI()
    register_error_handlers(app)
    app.include_router(upload_router)
    recorder = _Recorder()
    app.dependency_overrides[get_image_processor] = lambda: recorder
    return TestClient(app, raise_server_exceptions=False), recorder


def _post(client, **form):
    return client.post("/api/upload", data={k: str(v) for k, v in form.items()},
                       files={"file": ("room.jpg", b"\xff\xd8 not checked here", "image/jpeg")})


def test_room_size_reaches_the_pipeline_in_metres(client_and_recorder):
    client, rec = client_and_recorder
    _post(client, room_width_m=3.658, room_length_m=4.267, room_height_m=3.048, room_unit="ft")
    assert rec.kwargs["room_size_m"] == pytest.approx((3.658, 4.267, 3.048))
    assert rec.kwargs["room_unit"] == "ft"


def test_no_room_size_means_no_size_filter(client_and_recorder):
    client, rec = client_and_recorder
    _post(client)
    assert rec.kwargs["room_size_m"] is None


def test_width_without_length_is_ignored(client_and_recorder):
    client, rec = client_and_recorder
    _post(client, room_width_m=3.0)
    assert rec.kwargs["room_size_m"] is None


@pytest.mark.parametrize("form", [
    {"room_width_m": 0, "room_length_m": 4},          # zero
    {"room_width_m": -3, "room_length_m": 4},         # negative
    {"room_width_m": 3, "room_length_m": 45},         # far too large
    {"room_width_m": 3, "room_length_m": 4, "room_height_m": 12},
    {"room_width_m": "abc", "room_length_m": 4},      # not a number
    {"room_width_m": 3, "room_length_m": 4, "room_unit": "yards"},
])
def test_invalid_room_sizes_are_rejected_before_processing(client_and_recorder, form):
    client, rec = client_and_recorder
    res = _post(client, **form)
    assert res.status_code == 422
    assert rec.kwargs is None
