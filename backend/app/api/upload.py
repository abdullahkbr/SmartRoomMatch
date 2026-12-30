"""POST /api/upload Full pipeline response including: - ArUco marker detection - Sequential Scene Pipeline."""

import logging
import threading
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from app.services.image_processor import ImageProcessor, ProcessingResult
from app.services.scan_progress import FAILED, ID_PATTERN, STAGES, scan_progress

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["upload"])


# ── Response models ────────────────────────────────────────────────────────

class MarkerOut(BaseModel):
    found: bool
    count: int
    ids:   list[int]


class SceneItemOut(BaseModel):
    type:      str
    box:       list[int]
    label:     str
    color_hex: str | None = None


class RecommendationOut(BaseModel):
    id:          int
    name:        str
    category:    str
    subcategory: str
    price:       float
    image_url:   str
    similarity:  float
    # Blended style/colour/lighting/space score, and the per-signal values
    # behind it — surfaced so a recommendation can be explained, not just shown.
    match_score:   float | None = None
    match_reasons: dict[str, float] = Field(default_factory=dict)
    model_url:   str | None = None
    width_cm:    float | None = None
    depth_cm:    float | None = None
    height_cm:   float | None = None
    fits:        bool | None = None
    fit_confidence: str | None = None
    fit_warning: str | None = None
    # Clearly larger than the free floor. Still listed and staged at real
    # size, but labelled so the preview never implies it fits.
    oversized:   bool = False
    # "fits", "tight" or "too_large" against the free floor, and that floor's
    # largest clear rectangle as [width, depth] cm, for the label.
    fit_status:  str | None = None
    free_space_cm: list[float] | None = None
    # Colour bucket and the swatch it was read from, so a result can show
    # the colour it actually is rather than only the one that was asked for.
    color:       str | None = None
    color_hex:   str | None = None
    stock:       int = 0


class RelativeDimensionsOut(BaseModel):
    aspect_ratio:     float
    coverage_pct:     float
    shape_class:      str
    longest_axis_px:  float
    shortest_axis_px: float
    area_px:          int
    solidity:         float
    extent:           float
    orientation_deg:  float


class MetricDimensionsOut(BaseModel):
    length_cm:           float
    width_cm:            float
    area_cm2:            float
    margin_of_error_pct: float


class ScaleReferenceOut(BaseModel):
    source_label:    str
    dimension_used:  str
    assumed_cm:      float
    pixel_extent:    float
    cm_per_px:       float
    confidence:      float
    candidates_used: int


class RoomSpaceOut(BaseModel):
    calibration_mode: Literal[
        "calibrated_marker",
        "estimated_contextual",
        "uncalibrated_relative",
    ]
    is_metric_reliable:    bool
    user_guidance_message: str
    relative:              RelativeDimensionsOut | None = None
    dimensions:            MetricDimensionsOut | None = None
    scale_reference:       ScaleReferenceOut | None = None
    warnings:              list[str] = Field(default_factory=list)


class CameraPoseOut(BaseModel):
    """Solved camera pose, in the glTF world frame (+Y up, floor y=0, metres)."""

    # "marker" is measured and metric; "assumed" is a plausible reconstruction
    # from a standing-height camera and must not be presented as exact.
    source:          Literal["marker", "assumed"] = "marker"
    position:        list[float]
    target:          list[float]
    # Where on the photo the furniture stands, as (x, y) fractions.
    target_pixel_pct: list[float] = Field(default_factory=lambda: [0.5, 0.5])
    orbit_theta_deg: float
    orbit_phi_deg:   float
    orbit_radius_m:  float
    fov_deg:         float
    camera_height_m: float
    reprojection_error_px: float


class RoomStyleOut(BaseModel):
    """Colour/lighting evidence behind the ranking."""

    palette:           list[list[int]] = Field(default_factory=list)
    luminance:         float = 0.5
    warmth:            float = 0.0
    surfaces_detected: bool = False


class FreeSpaceOut(BaseModel):
    """The patch of floor the furniture was fitted into, measured in metres."""

    point_xz:      list[float] = Field(default_factory=list)
    point_px:      list[float] = Field(default_factory=list)
    clearance_m:   float = 0.0
    width_m:       float = 0.0
    depth_m:       float = 0.0
    area_m2:       float = 0.0
    total_area_m2: float = 0.0
    floor_area_m2: float = 0.0
    occupied_area_m2: float = 0.0
    free_pct: float = 0.0
    max_width_m: float = 0.0
    max_depth_m: float = 0.0
    scale_source: str = "assumed"


class PlacementGridOut(BaseModel):
    """Free-floor occupancy grid, bit-packed row-major (row = Z, column = X)."""

    origin_x: float
    origin_z: float
    cell_m: float
    cols: int
    rows: int
    free_bits: str   # base64, most significant bit first


class PlacementOut(BaseModel):
    """What the 3D preview needs to let the shopper move and turn the piece."""

    homography: list[list[float]]   # floor (X, Z) metres -> image pixels
    camera_xyz: list[float]          # camera in that floor frame
    image_size: list[int]            # [width, height] of the analysed image
    grid: PlacementGridOut
    margin_m: float                  # clearance every footprint must keep


class ZoneOut(BaseModel):
    """One empty floor zone in the analysed image's pixels, largest first."""

    id:      str
    x:       int
    y:       int
    w:       int
    h:       int
    area_px: int
    source:  Literal["auto", "manual"] = "auto"


class SceneAnalysisOut(BaseModel):
    step1:   dict[str, Any]   # HuggingFace — detected entities (walls/doors/windows/objects/furniture/humans)
    step2:   dict[str, Any]   # Groq — blocked_zones / placeable_zones
    step3:   dict[str, Any]   # Gemini — reviewed/refined output
    items:   list[SceneItemOut]  # final merged items list (drawn on processed image)
    timings: dict[str, float]
    recommendations: list[RecommendationOut] = []
    room_space: RoomSpaceOut | None = None
    # Drives the 3D viewer. Null only when no floor point could be resolved
    # at all, in which case the frontend shows the catalog image instead.
    camera_pose: CameraPoseOut | None = None
    room_style: RoomStyleOut | None = None
    free_space: FreeSpaceOut | None = None
    # Floor geometry for moving the piece in the 3D preview. Null whenever
    # free_space is, and the preview then offers no move or rotate controls.
    placement: PlacementOut | None = None
    recommendation_filter: dict[str, Any] = Field(default_factory=dict)
    # 1m grid drawn on the solved floor — lets a wrong floor plane be seen.
    floor_debug_url: str | None = None
    image_quality: dict[str, Any] | None = None
    objects: list[dict[str, Any]] = Field(default_factory=list)
    occlusion_url: str | None = None
    # Every empty floor zone the analyser found (Z1 = largest). The 3D room
    # view re-measures them in metres once the room's size is known.
    zones: list[ZoneOut] = Field(default_factory=list)


class UploadResponse(BaseModel):
    upload_id:           str
    filename:            str
    original_image_url:  str
    processed_image_url: str
    markers:              MarkerOut
    scene_analysis:        SceneAnalysisOut
    file_size_bytes:      int
    message:              str


# ── Dependency ────────────────────────────────────────────────────────────

def get_image_processor() -> ImageProcessor:
    raise NotImplementedError("ImageProcessor not wired — check main.py")


# ── Route ─────────────────────────────────────────────────────────────────

@router.post("/upload", response_model=UploadResponse,
             summary="Upload room image — full AI analysis pipeline")
async def upload_image(
    file: UploadFile = File(...),
    category: str | None = Form(default=None, description="Room the recommendations are for"),
    subcategory: str | None = Form(default=None, description="Furniture type the user wants"),
    max_price: float | None = Form(default=None, description="Most the user will spend, in PKR"),
    color: str | None = Form(default=None, description="Colour bucket the user wants"),
    room_width_m: float | None = Form(default=None, ge=1.5, le=20,
                                      description="Room width, wall to wall, metres"),
    room_length_m: float | None = Form(default=None, ge=1.5, le=20,
                                       description="Room length, wall to wall, metres"),
    room_height_m: float | None = Form(default=None, ge=2, le=6,
                                       description="Floor to ceiling, metres"),
    room_unit: Literal["ft", "m"] = Form(default="m",
                                         description="Unit the shopper typed the size in"),
    progress_id: str | None = Form(default=None, pattern=ID_PATTERN.pattern,
                                   description="Optional id the client polls at "
                                               "/api/upload/progress/{id} for the current step"),
    processor: ImageProcessor = Depends(get_image_processor),
) -> UploadResponse:
    try:
        response = await _upload(
            file, processor, progress_id,
            category=category, subcategory=subcategory, max_price=max_price, color=color,
            room_width_m=room_width_m, room_length_m=room_length_m,
            room_height_m=room_height_m, room_unit=room_unit,
        )
    except Exception:
        scan_progress.set(progress_id, FAILED)
        raise
    scan_progress.set(progress_id, "done")
    return response


_SCAN_LOCK = threading.Lock()


def _process_one_at_a_time(processor: ImageProcessor, progress_id: str | None, **kwargs: Any) -> ProcessingResult:
    with _SCAN_LOCK:
        return processor.process(
            **kwargs, on_stage=lambda name: scan_progress.set(progress_id, name),
        )


async def _upload(
    file: UploadFile, processor: ImageProcessor, progress_id: str | None, *,
    category: str | None, subcategory: str | None, max_price: float | None, color: str | None,
    room_width_m: float | None, room_length_m: float | None, room_height_m: float | None,
    room_unit: str,
) -> UploadResponse:
    scan_progress.set(progress_id, "queued")
    raw_bytes = await file.read()
    # Width and length only mean something together; height is optional.
    room_size_m = ((room_width_m, room_length_m, room_height_m)
                   if room_width_m and room_length_m else None)
    result: ProcessingResult = await run_in_threadpool(
        _process_one_at_a_time, processor, progress_id,
        filename     = file.filename or "upload.jpg",
        content_type = file.content_type or "image/jpeg",
        raw_bytes    = raw_bytes,
        category     = category,
        subcategory  = subcategory,
        max_price    = max_price,
        color        = color,
        room_size_m  = room_size_m,
        room_unit    = room_unit,
    )
    scan_progress.set(progress_id, "finishing")

    # ── Marker message ─────────────────────────────────────────────
    if result.markers.found:
        marker_msg = (
            f"{result.markers.count} ArUco marker(s) found — "
            f"IDs: {result.markers.ids}"
        )
    else:
        marker_msg = "No ArUco markers detected."

    # ── Scene analysis (sequential HF -> Groq -> Gemini pipeline) ────────
    sa = result.scene_analysis or {}

    room_space_out = _optional(RoomSpaceOut, sa.get("room_space"), "room_space")

    recs_out: list[RecommendationOut] = []
    for rec in sa.get("recommendations", []) or []:
        try:
            recs_out.append(RecommendationOut(**rec))
        except Exception as exc:
            logger.warning("Skipping malformed recommendation %s: %s", rec.get("id"), exc)

    camera_pose_out = _optional(CameraPoseOut, sa.get("camera_pose"), "camera_pose")
    room_style_out = _optional(RoomStyleOut, sa.get("room_style"), "room_style")
    free_space_out = _optional(FreeSpaceOut, sa.get("free_space"), "free_space")
    placement_out = _optional(PlacementOut, sa.get("placement"), "placement")

    scene_out = SceneAnalysisOut(
        step1   = sa.get("step1", {}) or {},
        step2   = sa.get("step2", {}) or {},
        step3   = sa.get("step3", {}) or {},
        items   = [
            SceneItemOut(
                type      = str(it.get("type", "")),
                box       = [int(v) for v in it.get("box", [0, 0, 0, 0])],
                label     = str(it.get("label", "")),
                color_hex = it.get("color_hex"),
            )
            for it in sa.get("items", []) or []
            if isinstance(it, dict) and it.get("box")
        ],
        timings = sa.get("timings", {}) or {},
        recommendations = recs_out,
        room_space = room_space_out,
        camera_pose = camera_pose_out,
        room_style = room_style_out,
        free_space = free_space_out,
        placement = placement_out,
        recommendation_filter = sa.get("recommendation_filter", {}) or {},
        floor_debug_url = sa.get("floor_debug_url"),
        image_quality = sa.get("image_quality"),
        objects = sa.get("objects") or [],
        occlusion_url = sa.get("occlusion_url"),
        zones = _zones_out(sa.get("zones")),
    )

    return UploadResponse(
        upload_id           = result.upload_id,
        filename             = result.filename,
        original_image_url   = result.original_path,
        processed_image_url  = result.processed_path,
        markers              = MarkerOut(
            found = result.markers.found,
            count = result.markers.count,
            ids   = result.markers.ids,
        ),
        scene_analysis        = scene_out,
        file_size_bytes       = result.file_size_bytes,
        message               = marker_msg,
    )


def _zones_out(raw: Any) -> list[ZoneOut]:
    """Validate the zone list one entry at a time, dropping malformed ones."""
    out: list[ZoneOut] = []
    for zone in raw if isinstance(raw, list) else []:
        try:
            out.append(ZoneOut(**zone))
        except Exception as exc:
            logger.warning("Skipping malformed zone %s: %s", zone, exc)
    return out


def _optional(model: type[BaseModel], raw: Any, name: str) -> BaseModel | None:
    """Validate one optional analysis block, dropping it rather than failing."""
    if not isinstance(raw, dict):
        return None
    try:
        return model(**raw)
    except Exception as exc:
        logger.warning("%s failed validation (non-fatal): %s", name, exc)
        return None


# ── Occlusion refresh ─────────────────────────────────────────────────────

class OcclusionIn(BaseModel):
    upload_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    # Where the furniture now stands, in the analysed image's pixels.
    x: float
    y: float


class OcclusionOut(BaseModel):
    # Null when nothing stands in front of that spot or the scan has expired;
    # the preview then simply draws the piece without an occlusion layer.
    occlusion_url: str | None = None


class ScanProgressOut(BaseModel):
    """The step a scan has reached. `stages` is the full ordered list, so the
    client can show "step 3 of 6" without hard-coding the pipeline."""
    stage: str
    stages: list[str]
    done: bool
    failed: bool


@router.get("/upload/progress/{progress_id}", response_model=ScanProgressOut,
            summary="Which step of a scan is running (for the progress bar)")
def upload_progress(progress_id: str) -> ScanProgressOut:
    if not ID_PATTERN.match(progress_id):
        raise HTTPException(status_code=422, detail="Invalid progress id.")
    stage = scan_progress.get(progress_id)
    if stage is None:
        # Not started yet (the upload is still arriving), expired, or unknown.
        raise HTTPException(status_code=404, detail="No scan with this id is in progress.")
    return ScanProgressOut(stage=stage, stages=list(STAGES), done=stage == "done", failed=stage == FAILED)


@router.post("/occlusion", response_model=OcclusionOut,
             summary="Recut the occlusion layer after the shopper moves a piece")
def refresh_occlusion(
    body: OcclusionIn,
    processor: ImageProcessor = Depends(get_image_processor),
) -> OcclusionOut:
    # A plain `def`: FastAPI runs it in a worker thread, so the image work
    # does not stall other requests the way an `async def` would.
    url = processor.refresh_occlusion(body.upload_id, (body.x, body.y))
    return OcclusionOut(occlusion_url=url)
