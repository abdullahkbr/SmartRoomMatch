"""Automatic furniture arrangement for the 3D room view."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Final, Iterable

from app.data.dimensions import ESTIMATED_SIZE_MARGIN, is_trusted

logger = logging.getLogger(__name__)

#: Pieces whose back must stand against a wall.
WALL_BACKED: Final[frozenset[str]] = frozenset({
    "beds", "wardrobes", "chest_of_drawers", "tv_stands", "sideboards",
    "credenzas", "desks", "bookshelves", "kitchen_sets", "bars", "consoles",
    "shoe_cabinets", "dressing_tables",
})

#: Pieces that need walking space in front of them (doors, drawers, getting
#: into bed). Beds are measured from the foot end.
NEEDS_FRONT_CLEARANCE: Final[frozenset[str]] = frozenset({
    "beds", "wardrobes", "chest_of_drawers", "sideboards", "credenzas",
    "tv_stands", "bookshelves", "kitchen_sets", "bars",
})
FRONT_CLEARANCE_M: Final[float] = 0.60

#: How many of one type a single zone may hold. Anything not listed: one.
PER_ZONE_LIMIT: Final[dict[str, int]] = {
    "nightstands": 2, "dining_chairs": 6, "office_chairs": 2,
    "outdoor_chairs": 4, "outdoor_armchairs": 2, "end_tables": 2,
}

PER_ROOM_LIMIT: Final[dict[str, int]] = {
    "beds": 1, "sofas": 1, "sectionals": 1, "loveseats": 1, "wardrobes": 2,
    "tv_stands": 1, "dining_tables": 1, "desks": 1, "kitchen_sets": 1,
    "kitchen_islands": 1, "bars": 1, "coffee_tables": 1, "daybeds": 1,
    "outdoor_sofas": 1, "outdoor_dining_tables": 1, "nightstands": 2,
    "office_chairs": 2, "dining_chairs": 8, "bar_stools": 4, "end_tables": 3,
    "accent_chairs": 3, "chest_of_drawers": 2, "bookshelves": 2,
}

#: The back of a wall piece may stand at most this far from the wall.
WALL_SNAP_M: Final[float] = 0.20
#: A nightstand counts as beside a bed within this gap.
BESIDE_M: Final[float] = 0.10
#: Pieces this tall or taller are kept out of zones the photo cannot see.
TALL_M: Final[float] = 1.0
#: Floor in front of a window kept free of furniture (any height): nothing
#: is placed in front of a window.
WINDOW_DEPTH_M: Final[float] = 0.60
#: Floor in front of a door kept free at least this deep (its swing, or a
#: walkway when the door is narrower than this).
DOOR_CLEAR_M: Final[float] = 0.90

#: Candidate positions are tried on this grid.
STEP_M: Final[float] = 0.10

MAX_PER_ZONE: Final[int] = 6
MAX_TOTAL: Final[int] = 24

#: Suggestions returned per zone, and at most this many of one furniture type
#: among them, so a zone shows choices rather than six near-identical chairs.
RECS_PER_ZONE: Final[int] = 6
RECS_PER_TYPE: Final[int] = 2

ANCHORS_BY_ROOM: Final[dict[str, tuple[str, ...]]] = {
    "Bedroom": ("beds", "wardrobes", "desks", "chest_of_drawers", "dressing_tables",
                "daybeds", "accent_chairs", "bookshelves", "benches"),
    "Living Room": ("sectionals", "sofas", "loveseats", "tv_stands", "accent_chairs",
                    "bookshelves", "consoles", "coffee_tables"),
    "Dining Room": ("dining_tables", "sideboards", "bars"),
    "Office": ("desks", "bookshelves", "accent_chairs"),
    "Kitchen": ("kitchen_islands", "kitchen_sets"),
    "Entryway": ("benches", "consoles"),
    "Outdoor": ("outdoor_sofas", "outdoor_dining_tables", "outdoor_daybeds",
                "chaise_lounges", "outdoor_armchairs", "outdoor_benches"),
}
#: Types from other rooms that suit a room (a desk and chair in a bedroom).
ROOM_EXTRAS: Final[dict[str, tuple[str, ...]]] = {
    "Bedroom": ("desks", "office_chairs", "accent_chairs", "end_tables", "bookshelves", "benches", "ottomans"),
    "Living Room": ("desks", "office_chairs", "benches"),
    "Dining Room": ("bookshelves", "consoles"),
    "Office": ("bookshelves", "accent_chairs", "end_tables"),
    "Kitchen": ("bar_stools", "dining_tables", "dining_chairs"),
    "Entryway": ("consoles", "bookshelves"),
    "Outdoor": (),
}
#: What goes with each anchor, and how many: placed near it, in this order.
COMPANIONS: Final[dict[str, tuple[tuple[str, int], ...]]] = {
    "beds": (("nightstands", 2), ("chest_of_drawers", 1)),
    "sofas": (("coffee_tables", 1), ("end_tables", 1), ("accent_chairs", 1)),
    "sectionals": (("coffee_tables", 1), ("end_tables", 1)),
    "loveseats": (("coffee_tables", 1), ("end_tables", 1)),
    "dining_tables": (("dining_chairs", 4),),
    "desks": (("office_chairs", 1),),
    "wardrobes": (("chest_of_drawers", 1),),
    "tv_stands": (("accent_chairs", 1),),
    "accent_chairs": (("end_tables", 1), ("ottomans", 1)),
    "kitchen_islands": (("bar_stools", 3),),
    "bars": (("bar_stools", 2),),
    "outdoor_sofas": (("outdoor_coffee_tables", 1), ("outdoor_armchairs", 2)),
    "outdoor_dining_tables": (("outdoor_chairs", 4),),
    "outdoor_armchairs": (("outdoor_coffee_tables", 1),),
}
#: Anchors that do the same job: a room gets one of each class.
ANCHOR_CLASS: Final[dict[str, str]] = {
    "sofas": "seating", "sectionals": "seating", "loveseats": "seating",
    "beds": "sleeping", "daybeds": "sleeping",
}
#: Companions that only make sense in front of their anchor.
FRONT_COMPANIONS: Final[frozenset[str]] = frozenset({
    "office_chairs", "coffee_tables", "outdoor_coffee_tables", "bar_stools", "ottomans",
})
#: Seats that face their anchor (a chair faces its desk or table); every
#: other companion faces the way its anchor does (nightstands by a bed).
FACES_ANCHOR: Final[frozenset[str]] = frozenset({
    "office_chairs", "dining_chairs", "bar_stools", "outdoor_chairs", "outdoor_armchairs", "accent_chairs",
})
#: A companion must stand within this distance of its anchor.
COMPANION_REACH_M: Final[float] = 1.0
#: At most this many groups per zone, and a second only while less than
#: FILL_CAP of the zone is covered: a useful set, not a full floor.
GROUPS_PER_ZONE: Final[int] = 2
FILL_CAP: Final[float] = 0.45

#: Fit verdicts. The first two are suggestions; the rest say why not.
FIT_OK: Final[str] = "fits"
FIT_ROTATED: Final[str] = "fits_rotated"
FIT_TOO_TALL: Final[str] = "too_tall"
FIT_TOO_BIG_FOR_ROOM: Final[str] = "too_large_for_room"
FIT_TOO_BIG_FOR_ZONE: Final[str] = "too_large_for_zone"
FIT_BLOCKED: Final[str] = "blocked"

#: Score weights.
W_SIMILARITY: Final[float] = 0.50
W_FILL: Final[float] = 0.35
RULE_BONUS: Final[float] = 0.15
REPEAT_PENALTY: Final[float] = 0.20

_EPS: Final[float] = 1e-6

Rect = tuple[float, float, float, float]   # x0, z0, x1, z1


@dataclass(frozen=True)
class Product:
    id: int
    name: str
    category: str
    subcategory: str
    price: float
    width_m: float
    depth_m: float
    height_m: float
    model_url: str | None = None
    image_url: str | None = None
    dims_source: str | None = None

    @property
    def size_trusted(self) -> bool:
        """False for type-default estimates: fit checks then add a margin."""
        return is_trusted(self.dims_source)

    def checked(self) -> "Product":
        """This product at the size fit checks should use."""
        if self.size_trusted:
            return self
        k = 1.0 + ESTIMATED_SIZE_MARGIN
        return Product(
            id=self.id, name=self.name, category=self.category,
            subcategory=self.subcategory, price=self.price,
            width_m=self.width_m * k, depth_m=self.depth_m * k,
            height_m=self.height_m * k, model_url=self.model_url,
            image_url=self.image_url, dims_source=self.dims_source,
        )


@dataclass(frozen=True)
class Zone:
    id: str
    x: float
    z: float
    width_m: float
    depth_m: float
    #: "auto" (floor the photo shows), "assumed" (floor below the photo's
    #: edge, never seen) or "manual" (the shopper's own).
    source: str = "auto"

    @property
    def unseen(self) -> bool:
        return self.source == "assumed"

    @property
    def rect(self) -> Rect:
        return (self.x, self.z, self.x + self.width_m, self.z + self.depth_m)

    @property
    def area(self) -> float:
        return self.width_m * self.depth_m


@dataclass(frozen=True)
class Opening:
    type: str        # "door" | "window"
    wall: str        # "back" | "left" | "right"
    x: float         # along the wall
    y: float
    w: float
    h: float


@dataclass(frozen=True)
class Obstacle:
    """An existing object on the floor (a sofa, a plant pot) that new furniture must keep clear of."""
    id: str
    label: str
    rect: Rect
    clearance_m: float = 0.0

    def blocked_rect(self) -> Rect:
        c = max(self.clearance_m, 0.0)
        return (self.rect[0] - c, self.rect[1] - c, self.rect[2] + c, self.rect[3] + c)


@dataclass
class Placement:
    placement_id: str
    product: Product
    zone_id: str
    rect: Rect
    rotation_deg: int

    def to_dict(self) -> dict:
        x0, z0, x1, z1 = self.rect
        p = self.product
        return {
            "placement_id": self.placement_id,
            "product_id": p.id,
            "name": p.name,
            "category": p.category,
            "subcategory": p.subcategory,
            "price": p.price,
            "zone_id": self.zone_id,
            "x": round((x0 + x1) / 2.0, 3),
            "z": round((z0 + z1) / 2.0, 3),
            "rotation_deg": self.rotation_deg,
            "width_m": round(p.width_m, 3),
            "depth_m": round(p.depth_m, 3),
            "height_m": round(p.height_m, 3),
            "model_url": p.model_url,
            "image_url": p.image_url,
            "dims_source": p.dims_source,
        }


@dataclass(frozen=True)
class FitCheck:
    """Whether one product can stand in one zone, and why or why not."""
    status: str
    rotation_deg: int | None = None
    reason: str = ""

    @property
    def fits(self) -> bool:
        return self.status in (FIT_OK, FIT_ROTATED)


@dataclass
class LayoutResult:
    placements: list[Placement] = field(default_factory=list)
    unfilled_zones: list[str] = field(default_factory=list)
    #: Why each unfilled zone got nothing (grouped arrangement only).
    reasons: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "placements": [p.to_dict() for p in self.placements],
            "unfilled_zones": self.unfilled_zones,
            "zone_reasons": self.reasons,
        }


# ── Geometry ────────────────────────────────────────────────────────────────

def overlaps(a: Rect, b: Rect) -> bool:
    """Interiors intersect; touching edges do not count."""
    return a[0] < b[2] - _EPS and b[0] < a[2] - _EPS and a[1] < b[3] - _EPS and b[1] < a[3] - _EPS


def inside(inner: Rect, outer: Rect) -> bool:
    return (inner[0] >= outer[0] - _EPS and inner[1] >= outer[1] - _EPS
            and inner[2] <= outer[2] + _EPS and inner[3] <= outer[3] + _EPS)


def footprint_size(product: Product, rotation_deg: int) -> tuple[float, float]:
    """(size along x, size along z) once turned."""
    if rotation_deg % 180 == 0:
        return (product.width_m, product.depth_m)
    return (product.depth_m, product.width_m)


def front_clearance(rect: Rect, rotation_deg: int, depth: float) -> Rect:
    """Strip of floor directly in front of a piece, `depth` deep."""
    x0, z0, x1, z1 = rect
    r = rotation_deg % 360
    if r == 0:
        return (x0, z1, x1, z1 + depth)
    if r == 180:
        return (x0, z0 - depth, x1, z0)
    if r == 90:
        return (x1, z0, x1 + depth, z1)
    return (x0 - depth, z0, x0, z1)


def back_gap(rect: Rect, rotation_deg: int, room: tuple[float, float]) -> float:
    """Distance from a piece's back to the wall behind it."""
    width, length = room
    x0, z0, x1, z1 = rect
    r = rotation_deg % 360
    return {0: z0, 180: length - z1, 90: x0, 270: width - x1}[r]


def door_swings(openings: Iterable[Opening], room: tuple[float, float]) -> list[Rect]:
    width, length = room
    out = []
    for op in openings:
        if op.type != "door":
            continue
        a0, a1, s = op.x, op.x + op.w, max(op.w, DOOR_CLEAR_M)
        if op.wall == "back":
            out.append((a0, 0.0, a1, min(s, length)))
        elif op.wall == "left":
            out.append((0.0, a0, min(s, width), a1))
        elif op.wall == "right":
            out.append((max(width - s, 0.0), a0, width, a1))
    return out


def window_strips(openings: Iterable[Opening], room: tuple[float, float]) -> list[Rect]:
    width, _ = room
    out = []
    for op in openings:
        if op.type != "window":
            continue
        a0, a1 = op.x, op.x + op.w
        if op.wall == "back":
            out.append((a0, 0.0, a1, WINDOW_DEPTH_M))
        elif op.wall == "left":
            out.append((0.0, a0, WINDOW_DEPTH_M, a1))
        elif op.wall == "right":
            out.append((width - WINDOW_DEPTH_M, a0, width, a1))
    return out


def obstacle_rects(obstacles: Iterable[Obstacle] | None, room: tuple[float, float]) -> list[Rect]:
    """Footprint plus clearance of each existing object, as floor no piece may overlap."""
    width, length = room
    out = []
    for ob in obstacles or ():
        r = _clip(ob.blocked_rect(), (0.0, 0.0, width, length))
        if r is not None:
            out.append(r)
    return out


def _steps(lo: float, hi: float) -> list[float]:
    """lo, lo+STEP, ..., always including hi. Empty when hi < lo."""
    if hi < lo - _EPS:
        return []
    vals, v = [], lo
    while v < hi - _EPS:
        vals.append(round(v, 4))
        v += STEP_M
    vals.append(round(hi, 4))
    return vals


# ── Arranger ────────────────────────────────────────────────────────────────

class LayoutService:
    """Greedy, rule-aware furniture packing. Stateless; safe to share."""

    def arrange(
        self,
        room: tuple[float, float, float],
        zones: list[Zone],
        products: list[Product],
        openings: list[Opening] | None = None,
        similarity: dict[int, float] | None = None,
        exclude_product_ids: Iterable[int] = (),
        ranked_ids: list[int] | None = None,
        zone_ids: Iterable[str] | None = None,
        fixed: list[Placement] | None = None,
        obstacles: list[Obstacle] | None = None,
    ) -> LayoutResult:
        """Fill `zones` with pieces from `products`."""
        width, length, height = room
        floor = (width, length)
        room_rect: Rect = (0.0, 0.0, width, length)
        openings = openings or []
        similarity = similarity or {}
        excluded = set(exclude_product_ids)
        showcase = bool(ranked_ids)
        if showcase:
            rank = {pid: i for i, pid in enumerate(dict.fromkeys(ranked_ids))}
            products = [p for p in products if p.id in rank]
            # First recommendation 1.0, last 0.0: the scanner's order decides.
            last = max(len(rank) - 1, 1)
            similarity = {pid: 1.0 - i / last for pid, i in rank.items()}

        pool = sorted(
            (p for p in products
             if p.id not in excluded and p.width_m > 0 and p.depth_m > 0
             and 0 < p.height_m <= height),
            key=lambda p: p.id,
        )
        sims = _normalise({p.id: similarity.get(p.id) for p in pool})
        swings = door_swings(openings, floor)
        # Existing objects (with their walking space) are floor nothing may
        # overlap, exactly like the strip in front of a window.
        windows = window_strips(openings, floor) + obstacle_rects(obstacles, floor)

        fixed = list(fixed or [])
        placed: list[Placement] = list(fixed)
        # Floor that must stay walkable: clearance strips of placed pieces.
        reserved: list[Rect] = [
            front_clearance(f.rect, f.rotation_deg, FRONT_CLEARANCE_M)
            for f in fixed if f.product.subcategory in NEEDS_FRONT_CLEARANCE
        ]
        taken_ids = {f.placement_id for f in fixed}
        result = LayoutResult()

        if zone_ids is not None:
            wanted = set(zone_ids)
            zones = [z for z in zones if z.id in wanted]
        # Floor the photo shows first, largest first; floor only assumed to be
        # empty (below the photo's edge) is filled last.
        ordered_zones = sorted(zones, key=lambda z: (z.unseen, -z.area, z.id))
        for zone in ordered_zones:
            zone_rect = _clip(zone.rect, room_rect)
            if zone_rect is None:
                result.unfilled_zones.append(zone.id)
                continue
            in_zone: list[Placement] = [f for f in fixed if f.zone_id == zone.id]
            per_zone = (1 if showcase else MAX_PER_ZONE) + len(in_zone)
            while len(in_zone) < per_zone and len(placed) < MAX_TOTAL + len(fixed):
                choice = self._best_candidate(
                    zone, zone_rect, pool, sims, placed, reserved, in_zone,
                    floor, swings, windows, showcase=showcase,
                )
                if choice is None:
                    break
                product, rect, rotation = choice
                placement = Placement(
                    placement_id=_next_id(taken_ids), product=product,
                    zone_id=zone.id, rect=rect, rotation_deg=rotation,
                )
                placed.append(placement)
                in_zone.append(placement)
                taken_ids.add(placement.placement_id)
                if product.subcategory in NEEDS_FRONT_CLEARANCE:
                    reserved.append(front_clearance(rect, rotation, FRONT_CLEARANCE_M))
            if len(in_zone) == len([f for f in fixed if f.zone_id == zone.id]):
                result.unfilled_zones.append(zone.id)

        result.placements = placed[len(fixed):]
        logger.info("Auto-arrange: %d pieces in %d zones, unfilled=%s",
                    len(result.placements), len(zones), result.unfilled_zones)
        return result

    # ── Grouped arrangement: a useful set of pieces per zone ──────────────

    def arrange_groups(
        self,
        room: tuple[float, float, float],
        zones: list[Zone],
        products: list[Product],
        room_type: str | None = None,
        openings: list[Opening] | None = None,
        similarity: dict[int, float] | None = None,
        exclude_product_ids: Iterable[int] = (),
        zone_ids: Iterable[str] | None = None,
        fixed: list[Placement] | None = None,
        obstacles: list[Obstacle] | None = None,
    ) -> LayoutResult:
        """Furnish each zone with one coherent group, chosen from every type."""
        width, length, height = room
        floor = (width, length)
        room_rect: Rect = (0.0, 0.0, width, length)
        openings = openings or []
        excluded = set(exclude_product_ids)
        pool = sorted(
            (p for p in products
             if p.id not in excluded and p.width_m > 0 and p.depth_m > 0
             and 0 < p.checked().height_m <= height),
            key=lambda p: p.id,
        )
        sims = _normalise({p.id: (similarity or {}).get(p.id) for p in pool})
        swings = door_swings(openings, floor)
        windows = window_strips(openings, floor) + obstacle_rects(obstacles, floor)
        by_type: dict[str, list[Product]] = {}
        for p in pool:
            by_type.setdefault(p.subcategory, []).append(p)

        fixed = list(fixed or [])
        placed: list[Placement] = list(fixed)
        reserved: list[Rect] = [
            front_clearance(f.rect, f.rotation_deg, FRONT_CLEARANCE_M)
            for f in fixed if f.product.subcategory in NEEDS_FRONT_CLEARANCE
        ]
        taken_ids = {f.placement_id for f in fixed}
        result = LayoutResult()
        if zone_ids is not None:
            wanted = set(zone_ids)
            zones = [z for z in zones if z.id in wanted]
        anchors = anchor_order(room_type, by_type)

        for zone in sorted(zones, key=lambda z: (z.unseen, -z.area, z.id)):
            zone_rect = _clip(zone.rect, room_rect)
            if zone_rect is None:
                result.unfilled_zones.append(zone.id)
                continue
            zone_area = (zone_rect[2] - zone_rect[0]) * (zone_rect[3] - zone_rect[1])
            added: list[Placement] = []
            groups = 0
            for anchor_type in anchors:
                if groups >= GROUPS_PER_ZONE or len(placed) >= MAX_TOTAL + len(fixed):
                    break
                if _room_count(placed, anchor_type) >= PER_ROOM_LIMIT.get(anchor_type, 1):
                    continue
                if _anchor_class_used(placed, anchor_type):
                    continue
                used = sum(_area(p.rect) for p in placed if p.zone_id == zone.id)
                if groups and used / zone_area > FILL_CAP:
                    break
                anchor = self._place_best(
                    by_type.get(anchor_type, []), zone, zone_rect, zone_area, sims,
                    placed, reserved, floor, swings, windows, taken_ids, near=None,
                    avoid_ids={p.product.id for p in placed},
                )
                if anchor is None:
                    continue
                group = [anchor]
                self._commit(anchor, placed, reserved, taken_ids)
                for comp_type, count in COMPANIONS.get(anchor_type, ()):
                    pair_id = None
                    for _ in range(count):
                        if _room_count(placed, comp_type) >= PER_ROOM_LIMIT.get(comp_type, 99):
                            break
                        # A pair (two nightstands, four chairs) matches: the
                        # same product repeats; otherwise each piece differs.
                        candidates = by_type.get(comp_type, [])
                        if pair_id is not None:
                            candidates = [p for p in candidates if p.id == pair_id]
                        piece = self._place_best(
                            candidates, zone, zone_rect, zone_area, sims, placed,
                            reserved, floor, swings, windows, taken_ids, near=anchor,
                            avoid_ids=set() if pair_id else {p.product.id for p in placed},
                        )
                        if piece is None:
                            break
                        pair_id = piece.product.id
                        group.append(piece)
                        self._commit(piece, placed, reserved, taken_ids)
                added.extend(group)
                groups += 1
            if not added:
                result.unfilled_zones.append(zone.id)
                result.reasons[zone.id] = self._why_empty(zone, pool, room, openings, obstacles)

        result.placements = placed[len(fixed):]
        logger.info("Grouped arrange (%s): %d pieces in %d zones, unfilled=%s",
                    room_type, len(result.placements), len(zones), result.unfilled_zones)
        return result

    def _place_best(self, candidates, zone, zone_rect, zone_area, sims, placed,
                    reserved, floor, swings, windows, taken_ids, near, avoid_ids):
        """Best-ranked candidate with a valid spot, as a Placement, or None."""
        beds = [p for p in placed if p.product.subcategory == "beds"]
        scored = []
        for product in candidates:
            if product.id in avoid_ids:
                continue
            checked = product.checked()
            if zone.unseen and checked.height_m >= TALL_M:
                continue
            area = checked.width_m * checked.depth_m
            if area > zone_area + _EPS:
                continue
            score = (W_SIMILARITY * sims.get(product.id, 0.5)
                     + W_FILL * min(area / zone_area, 1.0)
                     + (RULE_BONUS if product.size_trusted else 0.0))
            scored.append((-round(score, 9), product.id, product))
        scored.sort(key=lambda t: (t[0], t[1]))
        tried: set[tuple] = set()
        for _, _, product in scored:
            checked = product.checked()
            key = (product.subcategory, round(checked.width_m, 2), round(checked.depth_m, 2))
            if key in tried:
                continue
            spot = self._find_spot(checked, zone_rect, placed, reserved, floor,
                                   swings, windows, beds, near=near)
            if spot is None:
                tried.add(key)
                continue
            rect, rotation = spot
            if checked is not product:
                cx, cz = (rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2
                fx, fz = footprint_size(product, rotation)
                rect = (cx - fx / 2, cz - fz / 2, cx + fx / 2, cz + fz / 2)
            return Placement(placement_id=_next_id(taken_ids), product=product,
                             zone_id=zone.id, rect=rect, rotation_deg=rotation)
        return None

    @staticmethod
    def _commit(placement, placed, reserved, taken_ids):
        placed.append(placement)
        taken_ids.add(placement.placement_id)
        if placement.product.subcategory in NEEDS_FRONT_CLEARANCE:
            reserved.append(front_clearance(placement.rect, placement.rotation_deg, FRONT_CLEARANCE_M))

    def _why_empty(self, zone, pool, room, openings, obstacles=None) -> str:
        """The per-zone reason, as the recommendations panel words it."""
        rejected: dict[str, int] = {}
        for product in pool:
            check = self.check_fit(product, zone, room, openings, obstacles)
            if check.fits:
                # Fits alone but not beside what is already placed.
                rejected["occupied"] = rejected.get("occupied", 0) + 1
            else:
                rejected[check.status] = rejected.get(check.status, 0) + 1
        return _empty_reason(zone, rejected, len(pool), 0)

    # ── Per-zone recommendations ──────────────────────────────────────────

    def check_fit(
        self,
        product: Product,
        zone: Zone,
        room: tuple[float, float, float],
        openings: list[Opening] | None = None,
        obstacles: list[Obstacle] | None = None,
    ) -> FitCheck:
        """Can `product` stand in `zone` on its own?"""
        width, length, height = room
        floor = (width, length)
        p = product.checked()
        if p.height_m > height + _EPS:
            return FitCheck(FIT_TOO_TALL, reason=(
                f"{_cm(p.height_m)} tall; the ceiling is {_cm(height)}."))
        if zone.unseen and p.height_m >= TALL_M:
            return FitCheck(FIT_BLOCKED, reason=(
                "This space is outside your photo, so only low pieces are suggested for it."))
        if not _fits_rect(p, width, length):
            return FitCheck(FIT_TOO_BIG_FOR_ROOM, reason=(
                f"{_cm(p.width_m)} × {_cm(p.depth_m)} does not fit a "
                f"{_cm(width)} × {_cm(length)} room either way round."))
        zone_rect = _clip(zone.rect, (0.0, 0.0, width, length))
        if zone_rect is None:
            return FitCheck(FIT_TOO_BIG_FOR_ZONE, reason="This space lies outside the room.")
        zw, zd = zone_rect[2] - zone_rect[0], zone_rect[3] - zone_rect[1]
        if not _fits_rect(p, zw, zd):
            return FitCheck(FIT_TOO_BIG_FOR_ZONE, reason=(
                f"{_cm(p.width_m)} × {_cm(p.depth_m)} is larger than this "
                f"{_cm(zw)} × {_cm(zd)} space either way round."))
        openings = openings or []
        spot = self._find_spot(p, zone_rect, [], [], floor,
                               door_swings(openings, floor),
                               window_strips(openings, floor) + obstacle_rects(obstacles, floor), [])
        if spot is None:
            if p.subcategory in WALL_BACKED:
                why = "it must stand against a wall, and no wall spot here leaves a walkway clear"
            elif p.subcategory in NEEDS_FRONT_CLEARANCE:
                why = f"it needs {_cm(FRONT_CLEARANCE_M)} of walking space in front"
            elif obstacles:
                why = "it would block a door swing, a window or an existing object"
            else:
                why = "it would block a door swing or a window"
            return FitCheck(FIT_BLOCKED, reason=f"Fits the floor area, but {why}.")
        _, rotation = spot
        spare = _spare(p, rotation, zw, zd)
        if rotation % 180:
            return FitCheck(FIT_ROTATED, rotation,
                            f"Fits turned 90°, leaving {_cm(spare)} to spare.")
        return FitCheck(FIT_OK, rotation, f"Fits, leaving {_cm(spare)} to spare.")

    def recommend_for_zones(
        self,
        room: tuple[float, float, float],
        zones: list[Zone],
        products: list[Product],
        openings: list[Opening] | None = None,
        similarity: dict[int, float] | None = None,
        per_zone: int = RECS_PER_ZONE,
        unknown_size: int = 0,
        obstacles: list[Obstacle] | None = None,
    ) -> list[dict]:
        """Best-fitting products for each zone, judged one zone at a time."""
        similarity = similarity or {}
        pool = sorted(
            (p for p in products if p.width_m > 0 and p.depth_m > 0 and p.height_m > 0),
            key=lambda p: p.id,
        )
        sims = _normalise({p.id: similarity.get(p.id) for p in pool})
        width, length, _ = room
        out = []
        for zone in sorted(zones, key=lambda z: (-z.area, z.id)):
            zone_rect = _clip(zone.rect, (0.0, 0.0, width, length))
            zone_area = ((zone_rect[2] - zone_rect[0]) * (zone_rect[3] - zone_rect[1])
                         if zone_rect else 0.0)
            fitting: list[tuple[float, Product, FitCheck]] = []
            rejected: dict[str, int] = {}
            # Same type and footprint always gets the same verdict.
            verdicts: dict[tuple, FitCheck] = {}
            for product in pool:
                key = (product.subcategory, round(product.width_m, 3),
                       round(product.depth_m, 3), round(product.height_m, 3),
                       product.size_trusted)
                check = verdicts.get(key)
                if check is None:
                    check = verdicts[key] = self.check_fit(product, zone, room, openings, obstacles)
                if not check.fits:
                    rejected[check.status] = rejected.get(check.status, 0) + 1
                    continue
                fill = min(product.width_m * product.depth_m / zone_area, 1.0) if zone_area else 0.0
                score = (W_SIMILARITY * sims.get(product.id, 0.5) + W_FILL * fill
                         + (RULE_BONUS if product.size_trusted else 0.0))
                fitting.append((score, product, check))
            fitting.sort(key=lambda t: (-round(t[0], 9), t[1].id))

            picks, per_type = [], {}
            for score, product, check in fitting:
                if per_type.get(product.subcategory, 0) >= RECS_PER_TYPE:
                    continue
                per_type[product.subcategory] = per_type.get(product.subcategory, 0) + 1
                picks.append(_recommendation(product, zone.id, check, score))
                if len(picks) >= per_zone:
                    break
            out.append({
                "zone_id": zone.id,
                "zone_width_m": round(zone.width_m, 3),
                "zone_depth_m": round(zone.depth_m, 3),
                "considered": len(pool),
                "fitting_count": len(fitting),
                "rejected": rejected,
                "unknown_size": unknown_size,
                "recommendations": picks,
                "reason": None if picks else _empty_reason(zone, rejected, len(pool), unknown_size),
            })
        return out

    # ── Internals ─────────────────────────────────────────────────────────

    def _best_candidate(self, zone, zone_rect, pool, sims, placed, reserved,
                        in_zone, floor, swings, windows, showcase=False):
        zone_area = (zone_rect[2] - zone_rect[0]) * (zone_rect[3] - zone_rect[1])
        used_ids = {p.product.id for p in placed}
        counts: dict[str, int] = {}
        for p in in_zone:
            counts[p.product.subcategory] = counts.get(p.product.subcategory, 0) + 1
        room_counts: dict[str, int] = {}
        for p in placed:
            room_counts[p.product.subcategory] = room_counts.get(p.product.subcategory, 0) + 1
        beds = [p for p in placed if p.product.subcategory == "beds"]

        scored = []
        for product in pool:
            # Conservative on floor nobody has seen: only low pieces, so a
            # wardrobe never stands where the photo cannot confirm space.
            if zone.unseen and product.height_m >= TALL_M:
                continue
            if showcase:
                # Each zone shows a different recommendation.
                if product.id in used_ids:
                    continue
            else:
                # A nightstand belongs beside a bed. With no bed in the room
                # it is a small box standing alone, which reads as a mistake.
                if product.subcategory == "nightstands" and not beds:
                    continue
                if counts.get(product.subcategory, 0) >= PER_ZONE_LIMIT.get(product.subcategory, 1):
                    continue
                room_limit = PER_ROOM_LIMIT.get(product.subcategory)
                if room_limit is not None and room_counts.get(product.subcategory, 0) >= room_limit:
                    continue
            area = product.width_m * product.depth_m
            if area > zone_area + _EPS:
                continue
            score = W_SIMILARITY * sims.get(product.id, 0.5) + W_FILL * (area / zone_area)
            if product.subcategory in WALL_BACKED or (product.subcategory == "nightstands" and beds):
                score += RULE_BONUS
            if product.id in used_ids:
                score -= REPEAT_PENALTY
            scored.append((-round(score, 9), product.id, product))
        scored.sort(key=lambda t: (t[0], t[1]))

        # Pieces of one type and size share every spot, so a footprint that
        # found nowhere to stand is not searched again this step.
        no_room: set[tuple] = set()
        for _, _, product in scored:
            key = (product.subcategory, round(product.width_m, 2),
                   round(product.depth_m, 2), product.height_m >= TALL_M)
            if key in no_room:
                continue
            spot = self._find_spot(product, zone_rect, placed, reserved, floor,
                                   swings, windows, beds)
            if spot is not None:
                return (product, *spot)
            no_room.add(key)
        return None

    def _find_spot(self, product, zone_rect, placed, reserved, floor, swings,
                   windows, beds, near=None) -> tuple[Rect, int] | None:
        sub = product.subcategory
        wall_piece = sub in WALL_BACKED
        # Companions may turn any way, so they can face as their anchor does.
        rotations = (0, 90, 180, 270) if wall_piece or near is not None else (0, 90)

        candidates: list[tuple[float, int, float, float, Rect]] = []
        for rotation in rotations:
            fx, fz = footprint_size(product, rotation)
            for x0 in _steps(zone_rect[0], zone_rect[2] - fx):
                for z0 in _steps(zone_rect[1], zone_rect[3] - fz):
                    rect = (x0, z0, x0 + fx, z0 + fz)
                    gap = back_gap(rect, rotation, floor) if wall_piece else 0.0
                    if gap > WALL_SNAP_M + _EPS:
                        continue
                    pref = self._preference(rect, zone_rect, sub, beds, near)
                    if pref is None:
                        continue
                    # Flush against the wall beats merely near it.
                    pref += 10.0 * gap
                    if near is not None and rotation != _companion_facing(sub, rect, near):
                        pref += 0.3        # turned the way the set needs it
                    candidates.append((pref, rotation, x0, z0, rect))
        candidates.sort(key=lambda c: (round(c[0], 6), c[1], c[2], c[3]))

        for _, rotation, _, _, rect in candidates:
            if self._is_valid(product, rect, rotation, placed, reserved, floor, swings, windows):
                return rect, rotation
        return None

    @staticmethod
    def _preference(rect, zone_rect, sub, beds, near=None) -> float | None:
        """Lower is better. None rules the spot out entirely."""
        cx, cz = (rect[0] + rect[2]) / 2.0, (rect[1] + rect[3]) / 2.0
        if near is not None and sub != "nightstands":
            # A companion stands close to its anchor (a chair at its desk, a
            # table by its sofa), on its front side when it can.
            gap = _rect_gap(rect, near.rect)
            if gap > COMPANION_REACH_M:
                return None
            fx0, fz0, fx1, fz1 = front_clearance(near.rect, near.rotation_deg, COMPANION_REACH_M)
            in_front = fx0 - _EPS <= cx <= fx1 + _EPS and fz0 - _EPS <= cz <= fz1 + _EPS
            if sub in FRONT_COMPANIONS and not in_front:
                return None        # a desk chair beside the desk is not a desk chair
            return gap + (0.0 if in_front else 0.5)
        if sub == "nightstands" and beds:
            best = None
            for bed in beds:
                b = bed.rect
                r = bed.rotation_deg % 360
                if r in (0, 180):
                    side_gap = max(b[0] - rect[2], rect[0] - b[2])
                    along = rect[1] < b[3] and b[1] < rect[3]
                    head = b[1] if r == 0 else b[3]
                    from_head = abs(cz - head)
                else:
                    side_gap = max(b[1] - rect[3], rect[1] - b[3])
                    along = rect[0] < b[2] and b[0] < rect[2]
                    head = b[0] if r == 90 else b[2]
                    from_head = abs(cx - head)
                if along and -_EPS <= side_gap <= BESIDE_M:
                    # Closest to the head of the bed, where a nightstand goes.
                    best = from_head if best is None else min(best, from_head)
            return best
        zx, zz = (zone_rect[0] + zone_rect[2]) / 2.0, (zone_rect[1] + zone_rect[3]) / 2.0
        return abs(cx - zx) + abs(cz - zz)

    @staticmethod
    def _is_valid(product, rect, rotation, placed, reserved, floor, swings, windows) -> bool:
        width, length = floor
        if not inside(rect, (0.0, 0.0, width, length)):
            return False
        for other in placed:
            if overlaps(rect, other.rect):
                return False
        for strip in reserved:
            if overlaps(rect, strip):
                return False
        for swing in swings:
            if overlaps(rect, swing):
                return False
        for strip in windows:
            if overlaps(rect, strip):
                return False
        if product.subcategory in NEEDS_FRONT_CLEARANCE:
            clear = front_clearance(rect, rotation, FRONT_CLEARANCE_M)
            if not inside(clear, (0.0, 0.0, width, length)):
                return False
            for other in placed:
                if overlaps(clear, other.rect):
                    return False
        return True


def anchor_order(room_type: str | None, by_type: dict[str, list]) -> list[str]:
    """Anchor types to try, in order, limited to types the pool contains."""
    preferred = list(ANCHORS_BY_ROOM.get(room_type or "", ()))
    companions = {t for comps in COMPANIONS.values() for t, _ in comps}
    rest = sorted(
        (t for t in by_type if t not in preferred and t not in companions),
        key=lambda t: (-max(p.width_m * p.depth_m for p in by_type[t]), t),
    )
    return [t for t in preferred if t in by_type] + rest


def _companion_facing(sub: str, rect: Rect, anchor) -> int:
    """Rotation a companion should have: toward its anchor, or as it faces."""
    if sub not in FACES_ANCHOR:
        return anchor.rotation_deg % 360
    a = anchor.rect
    dx = (a[0] + a[2]) / 2 - (rect[0] + rect[2]) / 2
    dz = (a[1] + a[3]) / 2 - (rect[1] + rect[3]) / 2
    # Rotation 0 faces +z, 90 +x, 180 -z, 270 -x (see the module docstring).
    if abs(dx) > abs(dz):
        return 90 if dx > 0 else 270
    return 0 if dz > 0 else 180


def _room_count(placed: list, sub: str) -> int:
    return sum(1 for p in placed if p.product.subcategory == sub)


def _anchor_class_used(placed: list, sub: str) -> bool:
    cls = ANCHOR_CLASS.get(sub)
    return cls is not None and any(ANCHOR_CLASS.get(p.product.subcategory) == cls for p in placed)


def _area(rect: Rect) -> float:
    return (rect[2] - rect[0]) * (rect[3] - rect[1])


def _rect_gap(a: Rect, b: Rect) -> float:
    """Shortest distance between two rectangles (0 when touching)."""
    dx = max(b[0] - a[2], a[0] - b[2], 0.0)
    dz = max(b[1] - a[3], a[1] - b[3], 0.0)
    return (dx * dx + dz * dz) ** 0.5


def _next_id(taken: set[str]) -> str:
    n = len(taken) + 1
    while f"f{n}" in taken:
        n += 1
    return f"f{n}"


def _fits_rect(p: Product, w: float, d: float) -> bool:
    """Footprint fits a w × d rectangle at 0° or 90°."""
    return ((p.width_m <= w + _EPS and p.depth_m <= d + _EPS)
            or (p.depth_m <= w + _EPS and p.width_m <= d + _EPS))


def _spare(p: Product, rotation: int, w: float, d: float) -> float:
    fx, fz = footprint_size(p, rotation)
    return max(min(w - fx, d - fz), 0.0)


def _cm(metres: float) -> str:
    return f"{round(metres * 100):d} cm"


#: How each rejection is described in a zone's "nothing fits" summary.
_REJECTION_TEXT: Final[dict[str, str]] = {
    FIT_TOO_BIG_FOR_ZONE: "too wide or deep for this space",
    FIT_TOO_BIG_FOR_ROOM: "too large for the room",
    FIT_TOO_TALL: "taller than the ceiling",
    FIT_BLOCKED: "would block a door, window, existing object or walkway here",
}


def _empty_reason(zone: Zone, rejected: dict[str, int], considered: int, unknown: int) -> str:
    size = f"{_cm(zone.width_m)} × {_cm(zone.depth_m)}"
    if considered == 0:
        tail = f" ({unknown} had no recorded size)" if unknown else ""
        return f"No products of the chosen type were available to check{tail}."
    parts = [f"{n} {_REJECTION_TEXT.get(status, status)}"
             for status, n in sorted(rejected.items(), key=lambda kv: (-kv[1], kv[0]))]
    if unknown:
        parts.append(f"{unknown} had no recorded size")
    return f"Nothing fits this {size} space: " + "; ".join(parts) + "."


def _recommendation(p: Product, zone_id: str, check: FitCheck, score: float) -> dict:
    return {
        "zone_id": zone_id,
        "product_id": p.id,
        "name": p.name,
        "category": p.category,
        "subcategory": p.subcategory,
        "price": p.price,
        "width_cm": round(p.width_m * 100, 1),
        "depth_cm": round(p.depth_m * 100, 1),
        "height_cm": round(p.height_m * 100, 1),
        "dims_source": p.dims_source,
        "size_verified": p.size_trusted,
        "image_url": p.image_url,
        "model_url": p.model_url,
        "fit_status": check.status,
        "rotation_deg": check.rotation_deg,
        "fit_reason": check.reason + ("" if p.size_trusted else
                                      " Size is an estimate for this type, so a margin was allowed."),
        "score": round(score, 4),
    }


def _clip(rect: Rect, bounds: Rect) -> Rect | None:
    x0, z0 = max(rect[0], bounds[0]), max(rect[1], bounds[1])
    x1, z1 = min(rect[2], bounds[2]), min(rect[3], bounds[3])
    if x1 - x0 <= _EPS or z1 - z0 <= _EPS:
        return None
    return (x0, z0, x1, z1)


def _normalise(values: dict[int, float | None]) -> dict[int, float]:
    """Similarities rescaled to [0, 1]; unknown ones sit at 0.5."""
    known = [v for v in values.values() if v is not None]
    if not known:
        return {k: 0.5 for k in values}
    lo, hi = min(known), max(known)
    span = hi - lo
    return {
        k: (0.5 if v is None else (1.0 if span <= _EPS else (v - lo) / span))
        for k, v in values.items()
    }
