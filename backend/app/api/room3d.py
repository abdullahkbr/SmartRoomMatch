"""3D room view GET  /api/room3d/suggest/{upload_id}   pre-filled back-wall corners for the picker."""

import logging
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from app.core.exceptions import ValidationError
from app.services.room_3d_service import Room3DService, describe_zone, to_metres

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/room3d", tags=["room3d"])


# ── Models ────────────────────────────────────────────────────────────────

class ImageZoneOut(BaseModel):
    """An empty zone as the scan found it, in analysed-image pixels."""
    id: str
    x: int
    y: int
    w: int
    h: int
    area_px: int | None = None
    area_frac: float | None = None
    confidence: float | None = None
    source: str = "auto"
    units: str = "px"


class SuggestOut(BaseModel):
    corners: list[list[float]]            # TL, TR, BR, BL in analysed-image pixels
    vanishing_point: list[float]
    image_url: str
    image_size: list[int]                 # [width, height] the corners refer to
    #: What the starting corners were based on, and a heuristic 0..1 trust in
    #: them. Always a starting point: the shopper adjusts the handles.
    corner_source: Literal["image_lines", "camera_model", "wall_detection", "floor_detection", "default"] = "default"
    corner_confidence: float = 0.0
    zones: list[ImageZoneOut] = Field(default_factory=list)
    #: Counts of walls, doors and windows the scan detected.
    detections: dict[str, int] = Field(default_factory=dict)
    #: Verdict of the geometry check on the corners that were examined (see
    #: room_3d_service.assess_pose); None when there was no room size to check with.
    pose_status: str | None = None
    needs_review: bool = False
    review_reasons: list[str] = Field(default_factory=list)
    #: "exif" (from the photo) or "default" (assumed); None for older scans.
    lens_source: str | None = None


class ZoneEditIn(BaseModel):
    """A zone the shopper kept, moved, resized or drew, in room metres."""
    id: str = Field(min_length=1, max_length=20)
    x: float
    z: float
    width_m: float = Field(gt=0)
    depth_m: float = Field(gt=0)
    source: Literal["auto", "assumed", "manual"] = "manual"


class Room3DIn(BaseModel):
    upload_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    unit: Literal["ft", "m"] = "m"
    width: float = Field(gt=0)
    length: float = Field(gt=0)
    height: float = Field(gt=0)
    back_wall_corners: list[list[float]] = Field(min_length=4, max_length=4)
    # Optional: the shopper may move it; otherwise derived from the corners.
    vanishing_point: list[float] | None = Field(default=None, min_length=2, max_length=2)
    #: Corrected zones from an earlier build. When given they replace the
    #: detected ones (after a bounds check), so a rebuild keeps the edits.
    zones: list[ZoneEditIn] | None = Field(default=None, max_length=40)
    corner_source: Literal["image_lines", "camera_model", "wall_detection", "floor_detection",
                           "default", "user"] | None = None


class OpeningOut(BaseModel):
    type: Literal["door", "window"]
    wall: Literal["back", "left", "right"]
    x: float          # along the wall, metres
    y: float          # up from the floor, metres
    w: float
    h: float


class Zone3DOut(BaseModel):
    id: str
    x: float          # minimum corner on the floor, metres
    z: float
    width_m: float    # along x
    depth_m: float    # along z
    area_m2: float
    against_wall: str | None = None
    near: list[str] = Field(default_factory=list)
    source: Literal["auto", "assumed", "manual"] = "auto"
    units: Literal["m"] = "m"
    #: "estimated" from the photo, or "user_adjusted" once edited.
    dims_status: Literal["estimated", "user_adjusted", "measured"] = "estimated"
    #: 0..1 photo evidence for the zone (see room_3d_service.zone_confidence).
    confidence: float = 0.0


class ArucoCheckOut(BaseModel):
    used: bool
    scale_mismatch_pct: float | None = None


class Room3DOut(BaseModel):
    dimensions_m: dict[str, float]
    textures: dict[str, str]
    openings: list[OpeningOut]
    zones: list[Zone3DOut]
    aruco_check: ArucoCheckOut
    # Where the photo was taken from, in room metres — the inside view's
    # starting point.
    camera: dict[str, float]
    vanishing_point: list[float]
    # Share of each texture the photo actually showed (0..1).
    coverage: dict[str, float]
    #: The size exactly as the shopper typed it, before conversion.
    input: dict[str, float | str]
    coordinate_system: dict[str, str]
    #: What this reconstruction had to guess, in plain language.
    warnings: list[str]
    geometry: dict[str, Any] = Field(default_factory=dict)
    objects: list[dict[str, Any]] = Field(default_factory=list)
    #: How far the photo's size can be trusted for detection (`status`: ok | low |
    #: too_small), or null for a scan made before this was recorded.
    image_quality: dict[str, Any] | None = None


# ── Dependency ────────────────────────────────────────────────────────────

def get_room3d_service() -> Room3DService:
    raise NotImplementedError("Room3DService not wired — check main.py")


# ── Routes ────────────────────────────────────────────────────────────────

@router.get("/suggest/{upload_id}", response_model=SuggestOut,
            summary="Suggested back-wall corners for a scanned photo")
def suggest(
    upload_id: str,
    unit: Literal["ft", "m"] = "m",
    width: float | None = Query(default=None, gt=0),
    height: float | None = Query(default=None, gt=0),
    length: float | None = Query(default=None, gt=0),
    service: Room3DService = Depends(get_room3d_service),
) -> SuggestOut:
    width_m = to_metres(width, unit) if width else None
    height_m = to_metres(height, unit) if height else None
    length_m = to_metres(length, unit) if length else None
    return SuggestOut(**service.suggest_corners(upload_id, width_m, height_m, length_m).to_dict())


@router.post("", response_model=Room3DOut, summary="Build the 3D room at real size")
def build_room(body: Room3DIn, service: Room3DService = Depends(get_room3d_service)) -> Room3DOut:
    # A plain `def`: the texture warps run in a worker thread.
    width_m = to_metres(body.width, body.unit)
    length_m = to_metres(body.length, body.unit)
    height_m = to_metres(body.height, body.unit)
    result = service.build(
        body.upload_id, width_m, length_m, height_m,
        body.back_wall_corners,
        vanishing_point=body.vanishing_point,
        corner_source=body.corner_source,
    ).to_dict()
    if body.zones is not None:
        result["zones"] = _edited_zones(body.zones, (width_m, length_m, height_m),
                                        result["openings"], result["zones"])
    result["input"] = {"unit": body.unit, "width": body.width,
                       "length": body.length, "height": body.height}
    return Room3DOut(**result)


#: How far an edited zone may overhang the room (editor rounding) before it
#: is refused instead of clipped.
_ZONE_TOLERANCE_M = 0.05


class InvalidZoneError(ValidationError):
    error_code = "invalid_zone"


def _edited_zones(zones: list[ZoneEditIn], room, openings, detected) -> list[dict]:
    """The shopper's zones, bounds-checked, clipped and re-described."""
    width, length, _ = room
    t = _ZONE_TOLERANCE_M
    known = {z["id"]: z for z in detected}
    out = []
    for z in zones:
        if z.x < -t or z.z < -t or z.x + z.width_m > width + t or z.z + z.depth_m > length + t:
            raise InvalidZoneError(f"Zone {z.id} extends outside the room.", details={"zone_id": z.id})
        x, zz = max(z.x, 0.0), max(z.z, 0.0)
        w, d = min(z.width_m, width - x), min(z.depth_m, length - zz)
        zone = describe_zone(z.id, x, zz, w, d, room, openings, source=z.source)
        if z.source != "manual" and z.id in known:
            zone["confidence"] = known[z.id].get("confidence", zone["confidence"])
        out.append(zone)
    return out
