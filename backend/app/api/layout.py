"""Furniture layout for the 3D room view POST /api/layout/auto          fill the room's zones with furniture that fits POST /api/layout/recommend     products that fit each zone, with reasons POST /api/layout/{upload_id}   save the shopper's edited layout GET  /api/layout/{upload_id}   load it again"""

import logging
import math
from pathlib import Path as FilePath
from typing import Any, Literal

from fastapi import APIRouter, Depends, Path
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError, ValidationError
from app.data.dimensions import is_plausible_cm
from app.db.models import Product as ProductRow, RoomLayout
from app.db.session import get_db
from app.services import recommendation_service
from app.services.layout_service import ROOM_EXTRAS, LayoutService, Obstacle, Opening, Placement, Product, Zone

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/layout", tags=["layout"])

_UPLOAD_ID = r"^[0-9a-f]{32}$"
_service = LayoutService()

#: Model URLs are relative to the frontend root ("./assets/models/...").
_FRONTEND = FilePath(__file__).resolve().parents[3] / "frontend"

#: A zone may overhang the room by this much (rounding in the editor and the
#: 5 cm floor grid) before it is refused rather than clipped.
ZONE_TOLERANCE_M = 0.05

#: Largest walking space an existing object may reserve around itself.
MAX_CLEARANCE_M = 1.5


class InvalidZoneError(ValidationError):
    error_code = "invalid_zone"


# ── Models ────────────────────────────────────────────────────────────────

class RoomIn(BaseModel):
    width: float = Field(gt=0, le=20)
    length: float = Field(gt=0, le=20)
    height: float = Field(gt=0, le=20)


class ZoneIn(BaseModel):
    id: str = Field(min_length=1, max_length=20)
    x: float
    z: float
    width_m: float = Field(gt=0)
    depth_m: float = Field(gt=0)
    #: "auto" (seen in the photo), "assumed" (below the photo's edge, never
    #: seen) or "manual" (drawn or edited by the shopper).
    source: Literal["auto", "assumed", "manual"] = "auto"


class OpeningIn(BaseModel):
    type: Literal["door", "window"]
    wall: Literal["back", "left", "right"]
    x: float
    y: float = 0.0
    w: float = Field(gt=0)
    h: float = Field(gt=0)


class ObstacleIn(BaseModel):
    """An existing object on the floor, as the 3D room reported it."""
    id: str = Field(min_length=1, max_length=20)
    label: str = Field(default="", max_length=40)
    x: float
    z: float
    width_m: float = Field(gt=0, le=20)
    depth_m: float = Field(gt=0, le=20)
    clearance_m: float = Field(default=0.0, ge=0, le=MAX_CLEARANCE_M)


class FixedPlacementIn(BaseModel):
    """A piece already in the layout that auto-arrange must work around."""
    placement_id: str = Field(min_length=1, max_length=20)
    product_id: int
    subcategory: str = ""
    zone_id: str = ""
    x: float
    z: float
    rotation_deg: int = 0
    width_m: float = Field(gt=0)
    depth_m: float = Field(gt=0)
    height_m: float = Field(gt=0)


class _RoomScoped(BaseModel):
    """Zones and openings in one room, with zones checked against it."""
    room: RoomIn
    zones: list[ZoneIn] = Field(default_factory=list, max_length=40)
    openings: list[OpeningIn] = Field(default_factory=list, max_length=40)
    #: Existing objects to keep clear of (optional: older clients send none).
    obstacles: list[ObstacleIn] = Field(default_factory=list, max_length=40)

    @model_validator(mode="after")
    def _zones_inside_room(self):
        w, l = self.room.width, self.room.length
        t = ZONE_TOLERANCE_M
        seen = set()
        for z in self.zones:
            if z.id in seen:
                raise InvalidZoneError(f"Zone id {z.id} is used twice.", details={"zone_id": z.id})
            seen.add(z.id)
            if z.x < -t or z.z < -t or z.x + z.width_m > w + t or z.z + z.depth_m > l + t:
                raise InvalidZoneError(
                    f"Zone {z.id} extends outside the {w:g} × {l:g} m room.",
                    details={"zone_id": z.id},
                )
        return self


class AutoLayoutIn(_RoomScoped):
    upload_id: str = Field(pattern=_UPLOAD_ID)
    category: str | None = None
    subcategories: list[str] | None = None
    exclude_product_ids: list[int] = Field(default_factory=list)
    #: The scanner's recommendations, best first. When given, only these are
    #: placed, one different piece per empty zone (see LayoutService.arrange).
    product_ids: list[int] | None = Field(default=None, max_length=64)
    #: Arrange only these zones ("arrange this space"); all when omitted.
    zone_ids: list[str] | None = Field(default=None, max_length=40)
    #: Pieces kept where they are. Only meaningful with `zone_ids`: a whole-
    #: room arrange starts from an empty room.
    fixed: list[FixedPlacementIn] = Field(default_factory=list, max_length=64)
    mode: Literal["fill", "groups"] = "fill"
    #: The shopper's own limits; hard filters when given.
    max_price: float | None = Field(default=None, gt=0)
    color: str | None = Field(default=None, max_length=30)


class ZoneRecommendIn(_RoomScoped):
    upload_id: str = Field(pattern=_UPLOAD_ID)
    category: str | None = None
    subcategories: list[str] | None = None
    per_zone: int = Field(default=6, ge=1, le=20)
    max_price: float | None = Field(default=None, gt=0)
    color: str | None = Field(default=None, max_length=30)


class PlacementOut(BaseModel):
    placement_id: str
    product_id: int
    name: str
    category: str
    subcategory: str
    price: float
    zone_id: str
    x: float
    z: float
    rotation_deg: int
    width_m: float
    depth_m: float
    height_m: float
    model_url: str | None = None
    image_url: str | None = None
    dims_source: str | None = None


class ZoneRecommendationOut(BaseModel):
    zone_id: str
    product_id: int
    name: str
    category: str
    subcategory: str
    price: float
    width_cm: float
    depth_cm: float
    height_cm: float
    dims_source: str | None = None
    #: False when the size is a type-default estimate rather than measured.
    size_verified: bool
    image_url: str | None = None
    model_url: str | None = None
    fit_status: Literal["fits", "fits_rotated"]
    rotation_deg: int | None = None
    fit_reason: str
    score: float


class ZoneRecommendationsOut(BaseModel):
    zone_id: str
    zone_width_m: float
    zone_depth_m: float
    considered: int
    fitting_count: int
    #: Products ruled out, by reason: too_large_for_zone, too_large_for_room,
    #: too_tall, blocked.
    rejected: dict[str, int]
    unknown_size: int
    recommendations: list[ZoneRecommendationOut]
    #: Why the list is empty; null when it is not.
    reason: str | None = None


class ZoneRecommendOut(BaseModel):
    zones: list[ZoneRecommendationsOut]
    #: Room-level statement of how far the sizes can be trusted.
    note: str


class AutoLayoutOut(BaseModel):
    placements: list[PlacementOut]
    unfilled_zones: list[str]
    #: Why each unfilled zone got nothing ("groups" mode); empty otherwise.
    zone_reasons: dict[str, str] = Field(default_factory=dict)


class SavedLayoutIn(BaseModel):
    # The editor's whole state ({room, zones, placements}). Stored as given:
    # it is the shopper's own arrangement, read back only by the same page.
    layout: dict[str, Any]


class SavedLayoutOut(BaseModel):
    upload_id: str
    layout: dict[str, Any]


# ── Routes ────────────────────────────────────────────────────────────────

@router.post("/auto", response_model=AutoLayoutOut,
             summary="Automatically place furniture that fits each empty zone")
def auto_layout(body: AutoLayoutIn, db: Session = Depends(get_db)) -> AutoLayoutOut:
    grouped = body.mode == "groups"
    products, _ = _catalogue(
        db, body.category, body.subcategories, body.product_ids,
        with_extras=grouped, max_price=body.max_price, color=body.color,
    )

    service = recommendation_service.active_service()
    similarity = service.similarity_for_room(body.upload_id) if service else {}

    ranked = body.product_ids
    if ranked:
        has_model = {p.id for p in products if _model_on_disk(p.model_url)}
        ranked = ([i for i in ranked if i in has_model]
                  + [i for i in ranked if i not in has_model])

    common = dict(
        room=(body.room.width, body.room.length, body.room.height),
        zones=[Zone(z.id, z.x, z.z, z.width_m, z.depth_m, z.source) for z in body.zones],
        products=products,
        openings=[Opening(o.type, o.wall, o.x, o.y, o.w, o.h) for o in body.openings],
        similarity=similarity,
        exclude_product_ids=body.exclude_product_ids,
        zone_ids=body.zone_ids,
        fixed=[_fixed(f) for f in body.fixed] if body.zone_ids is not None else None,
        obstacles=_obstacles(body.obstacles),
    )
    if grouped:
        result = _service.arrange_groups(room_type=body.category, **common)
    else:
        result = _service.arrange(ranked_ids=ranked, **common)
    return AutoLayoutOut(**result.to_dict())


@router.post("/recommend", response_model=ZoneRecommendOut,
             summary="Products that physically fit each empty zone")
def recommend_for_zones(body: ZoneRecommendIn, db: Session = Depends(get_db)) -> ZoneRecommendOut:
    """Each zone judged on its own: footprint at 0°/90°, the ceiling, walls, door swings, windows and walking space."""
    products, unknown = _catalogue(
        db, body.category, body.subcategories, None,
        with_extras=not body.subcategories, max_price=body.max_price, color=body.color,
    )
    service = recommendation_service.active_service()
    similarity = service.similarity_for_room(body.upload_id) if service else {}
    zones = _service.recommend_for_zones(
        room=(body.room.width, body.room.length, body.room.height),
        zones=[Zone(z.id, z.x, z.z, z.width_m, z.depth_m, z.source) for z in body.zones],
        products=products,
        openings=[Opening(o.type, o.wall, o.x, o.y, o.w, o.h) for o in body.openings],
        similarity=similarity,
        per_zone=body.per_zone,
        unknown_size=unknown,
        obstacles=_obstacles(body.obstacles),
    )
    return ZoneRecommendOut(zones=zones, note=(
        "Space sizes are estimated from one photo and your room size; "
        "measure before buying. Pieces marked 'size estimated' use a typical "
        "size for their type and were given extra margin."))


@router.post("/{upload_id}", response_model=SavedLayoutOut, summary="Save an edited layout")
def save_layout(
    body: SavedLayoutIn,
    upload_id: str = Path(pattern=_UPLOAD_ID),
    db: Session = Depends(get_db),
) -> SavedLayoutOut:
    row = db.query(RoomLayout).filter(RoomLayout.upload_id == upload_id).first()
    if row is None:
        row = RoomLayout(upload_id=upload_id, layout=body.layout)
        db.add(row)
    else:
        row.layout = body.layout
    db.commit()
    return SavedLayoutOut(upload_id=upload_id, layout=body.layout)


@router.get("/{upload_id}", response_model=SavedLayoutOut, summary="Load a saved layout")
def load_layout(
    upload_id: str = Path(pattern=_UPLOAD_ID),
    db: Session = Depends(get_db),
) -> SavedLayoutOut:
    row = db.query(RoomLayout).filter(RoomLayout.upload_id == upload_id).first()
    if row is None:
        raise NotFoundError("No saved layout for this scan.", details={"upload_id": upload_id})
    return SavedLayoutOut(upload_id=upload_id, layout=row.layout)


def _model_on_disk(url: str | None) -> bool:
    if not url:
        return False
    path = (_FRONTEND / url.removeprefix("./")).resolve()
    return path.is_file() and _FRONTEND in path.parents


def _catalogue(db: Session, category, subcategories, product_ids, *,
               with_extras: bool = False, max_price: float | None = None,
               color: str | None = None) -> tuple[list[Product], int]:
    """Visible products with sizes, and how many were skipped for having none."""
    query = db.query(ProductRow).filter(ProductRow.is_hidden.is_(False))
    extras = ROOM_EXTRAS.get(category or "", ()) if with_extras else ()
    if category and extras:
        query = query.filter(or_(ProductRow.category == category, ProductRow.subcategory.in_(extras)))
    elif category:
        query = query.filter(ProductRow.category == category)
    if max_price:
        query = query.filter(ProductRow.price <= max_price)
    if color:
        query = query.filter(ProductRow.color == color)
    if subcategories:
        query = query.filter(ProductRow.subcategory.in_(subcategories))
    if product_ids:
        query = query.filter(ProductRow.id.in_(product_ids))
    products = [_as_product(row) for row in query.all()]
    usable = [p for p in products if p is not None]
    return usable, len(products) - len(usable)


def _obstacles(items: list[ObstacleIn]) -> list[Obstacle]:
    return [Obstacle(o.id, o.label, (o.x, o.z, o.x + o.width_m, o.z + o.depth_m), o.clearance_m)
            for o in items]


def _fixed(f: FixedPlacementIn) -> Placement:
    product = Product(id=f.product_id, name="", category="", subcategory=f.subcategory,
                      price=0.0, width_m=f.width_m, depth_m=f.depth_m, height_m=f.height_m)
    # A shopper may turn a piece to any angle: it then reserves the box
    # around it, and faces whichever quarter turn is nearest.
    a = math.radians(f.rotation_deg)
    c, s = abs(math.cos(a)), abs(math.sin(a))
    fx, fz = f.width_m * c + f.depth_m * s, f.width_m * s + f.depth_m * c
    rect = (f.x - fx / 2, f.z - fz / 2, f.x + fx / 2, f.z + fz / 2)
    return Placement(placement_id=f.placement_id, product=product, zone_id=f.zone_id,
                     rect=rect, rotation_deg=(round(f.rotation_deg / 90) * 90) % 360)


def _as_product(row: ProductRow) -> Product | None:
    if not all(is_plausible_cm(v) for v in (row.width_cm, row.depth_cm, row.height_cm)):
        return None
    return Product(
        id=int(row.id), name=row.name, category=row.category,
        subcategory=row.subcategory, price=float(row.price),
        width_m=float(row.width_cm) / 100.0,
        depth_m=float(row.depth_cm) / 100.0,
        height_m=float(row.height_cm) / 100.0,
        model_url=row.model_url, image_url=row.image_url,
        dims_source=getattr(row, "dims_source", None),
    )
