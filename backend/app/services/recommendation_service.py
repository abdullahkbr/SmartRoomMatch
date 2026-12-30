"""Recommendation Service — ranks catalog furniture for a specific room."""

import hashlib
import logging
import os
from collections import OrderedDict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from PIL import Image

from app.db.models import Feedback, Product
from app.db.session import SessionLocal
from app.services.clip_service import ClipService
from app.services.room_style import (
    RoomStyle,
    colour_harmony_score,
    dominant_product_colour,
    lighting_score,
    compatibility,
)

logger = logging.getLogger(__name__)

W_STYLE = 0.35
W_COLOUR = 0.30
W_LIGHT = 0.20
W_SPACE = 0.15

W_FEEDBACK = 0.20

#: Every vote counts a little everywhere (the piece is disliked in general),
#: and counts more the more the voter's room resembled this one.
FEEDBACK_GLOBAL_WEIGHT = 0.30
#: Room similarity (CLIP cosine) mapped to 0-1 between these bounds.
ROOM_SIM_FLOOR = 0.60
ROOM_SIM_CEIL = 1.00
#: Prior pseudo-votes of zero. One stray vote should nudge, not decide.
FEEDBACK_PRIOR = 3.0
#: Scans remembered so a vote can find the room it was about.
_ROOM_MEMORY = 300

_ACTIVE: "RecommendationService | None" = None


def active_service() -> "RecommendationService | None":
    """The running recommender, for the feedback endpoint."""
    return _ACTIVE


_CACHE_PATH = Path(
    os.environ.get("ROOMFIT_CLIP_CACHE")
    or Path(__file__).resolve().parents[2] / "storage" / "clip_cache.npz"
)

_CACHE_VERSION = 2
_FRONTEND_ROOT = Path(__file__).resolve().parents[3] / "frontend"


#: A rebuilt cache must still contain at least this share of the products the
#: existing cache holds, or the existing file is kept.
REPLACE_MIN_COVERAGE = 0.8
#: Output size of CLIP ViT-B/32 image embeddings.
EMBEDDING_DIM = 512


def catalogue_fingerprint(pairs) -> str:
    """Stable identity of a catalogue: a hash of its (product id, image) pairs."""
    h = hashlib.sha256()
    for pid, url in sorted((int(p), str(u)) for p, u in pairs):
        h.update(f"{pid}:{url}\n".encode("utf-8"))
    return h.hexdigest()


def validate_embeddings(ids, embeddings, colours, lumas) -> str | None:
    """Why these arrays must not be cached, or None when they are sound."""
    try:
        ids = np.asarray(ids)
        embeddings = np.asarray(embeddings)
        n = len(ids)
        if n == 0:
            return "no products"
        if embeddings.ndim != 2 or embeddings.shape != (n, EMBEDDING_DIM):
            return f"embedding matrix has shape {embeddings.shape}, expected ({n}, {EMBEDDING_DIM})"
        if len(set(ids.tolist())) != n:
            return "duplicate product ids"
        if len(colours) != n or len(lumas) != n:
            return "colour/luminance rows do not match the products"
        if not np.isfinite(embeddings).all():
            return "embeddings contain NaN or infinite values"
        norms = np.linalg.norm(embeddings, axis=1)
        if not np.allclose(norms, 1.0, atol=1e-2):
            return "embeddings are not unit length"
    except Exception as exc:  # defensive: never let validation itself crash a start-up
        return f"validation failed: {exc}"
    return None


def read_cache_summary(path: Path) -> dict | None:
    """What a cache file holds ({ids, count, fingerprint, ...}), or None if unreadable/empty."""
    try:
        # Closed on exit: an open handle makes the rename in write_cache_atomic
        # fail on Windows ("Access is denied").
        with open(path, "rb") as fh, np.load(fh) as data:
            ids = data["product_ids"]
            if len(ids) == 0:
                return None
            return {
                "ids": {int(x) for x in ids.tolist()},
                "count": int(len(ids)),
                "fingerprint": str(data["fingerprint"]) if "fingerprint" in data.files else None,
                "built_at": str(data["built_at"]) if "built_at" in data.files else None,
            }
    except Exception:
        return None


def may_replace(existing_ids: set[int] | None, new_ids: set[int]) -> bool:
    """Whether a freshly built cache may replace the one on disk."""
    if not existing_ids:
        return True                                   # nothing worth protecting
    covered = len(existing_ids & new_ids) / len(existing_ids)
    return covered >= REPLACE_MIN_COVERAGE


def write_cache_atomic(path: Path, **arrays) -> None:
    """Write the .npz next to its final name, then rename it into place."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp-{os.getpid()}")
    try:
        with open(tmp, "wb") as fh:
            np.savez(fh, **arrays)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    finally:
        try:
            tmp.unlink()
        except FileNotFoundError:
            pass


class RecommendationService:
    def __init__(self, clip_service: ClipService, cache_path: Path | None = None) -> None:
        self._clip = clip_service
        self._cache_path = Path(cache_path) if cache_path else _CACHE_PATH
        self._product_ids: np.ndarray | None = None
        self._embeddings: np.ndarray | None = None
        # Dominant colour (BGR) and luminance per product, same row order
        # as `_embeddings`. Cached with them so a cold start costs one pass.
        self._colours: np.ndarray | None = None
        self._lumas: np.ndarray | None = None
        # upload_id -> room embedding, newest last.
        self._rooms: "OrderedDict[str, np.ndarray]" = OrderedDict()
        global _ACTIVE
        _ACTIVE = self

    # ── Feedback learning ───────────────────────────────────────────────

    def remember_room(self, upload_id: str | None, vec: np.ndarray) -> None:
        if not upload_id:
            return
        self._rooms[upload_id] = np.asarray(vec, dtype=np.float32)
        self._rooms.move_to_end(upload_id)
        while len(self._rooms) > _ROOM_MEMORY:
            self._rooms.popitem(last=False)

    def room_vector(self, upload_id: str) -> np.ndarray | None:
        return self._rooms.get(upload_id)

    def similarity_for_room(self, upload_id: str) -> dict[int, float]:
        """CLIP similarity of every catalog product to a scanned room."""
        room_vec = self.room_vector(upload_id)
        if room_vec is None or self._embeddings is None or self._product_ids is None:
            return {}
        sims = self._embeddings @ room_vec
        return {int(pid): float(s) for pid, s in zip(self._product_ids, sims)}

    def _feedback_scores(self, room_vec: np.ndarray, count: int) -> np.ndarray | None:
        """Learned adjustment per product, in [-1, 1]; None when nothing is known."""
        db = SessionLocal()
        try:
            rows = db.query(Feedback.product_id, Feedback.vote, Feedback.room_embedding).all()
        except Exception as exc:
            logger.warning("RecommendationService: feedback lookup failed: %s", exc)
            return None
        finally:
            db.close()
        if not rows:
            return None

        index = {int(pid): i for i, pid in enumerate(self._product_ids)}
        num = np.zeros(count, dtype=np.float64)
        den = np.zeros(count, dtype=np.float64)
        for pid, vote, blob in rows:
            i = index.get(int(pid))
            if i is None:
                continue
            w = FEEDBACK_GLOBAL_WEIGHT
            if blob:
                vec = np.frombuffer(blob, dtype=np.float32)
                if vec.shape == room_vec.shape:
                    sim = float(vec @ room_vec)
                    local = (sim - ROOM_SIM_FLOOR) / (ROOM_SIM_CEIL - ROOM_SIM_FLOOR)
                    w += (1.0 - FEEDBACK_GLOBAL_WEIGHT) * float(np.clip(local, 0.0, 1.0))
            num[i] += float(vote) * w
            den[i] += w
        if not den.any():
            return None
        return (num / (den + FEEDBACK_PRIOR)).astype(np.float32)

    # ── Catalog embedding cache ─────────────────────────────────────────

    def ensure_catalog_embeddings(self, *, force: bool = False, allow_replace: bool = False) -> None:
        """Loads cached embeddings if valid, otherwise (re)builds them."""
        db = SessionLocal()
        try:
            products = db.query(Product).order_by(Product.id).all()
        finally:
            db.close()

        if not products:
            logger.warning("RecommendationService: no products in catalog — nothing to embed (cache file left as it is).")
            self._product_ids = np.array([], dtype=int)
            self._embeddings = np.zeros((0, EMBEDDING_DIM))
            return

        if not force and self._try_load_cache(expected_count=len(products)):
            logger.info("RecommendationService: loaded %d cached catalog embeddings.", len(products))
            return

        logger.info("RecommendationService: building catalog embeddings for %d products (first run, ~1-2 min on CPU)...", len(products))
        images: list[Image.Image] = []
        valid_ids: list[int] = []
        colours: list[tuple[float, float, float]] = []
        lumas: list[float] = []
        for p in products:
            path = self._resolve_image_path(p.image_url)
            if path is None or not path.exists():
                continue
            try:
                image = Image.open(path).convert("RGB")
                images.append(image)
                valid_ids.append(p.id)
                colour, luma = dominant_product_colour(
                    np.asarray(image.resize((96, 96)))
                )
                colours.append(colour)
                lumas.append(luma)
            except Exception as exc:
                logger.warning("RecommendationService: could not open %s: %s", path, exc)

        if not valid_ids:
            # No product image could be read (a catalogue of test rows, or the
            # images are missing). Nothing to embed and nothing to cache.
            logger.warning("RecommendationService: none of the %d products has a readable image — "
                           "no embeddings built and the cache file is left as it is.", len(products))
            self._product_ids = np.array([], dtype=int)
            self._embeddings = np.zeros((0, EMBEDDING_DIM))
            return

        # An exception here (model failure) propagates before anything is
        # written, so the previous cache survives a failed build.
        embeddings = self._clip.embed_images(images)
        ids = np.array(valid_ids, dtype=int)
        colours_arr = np.array(colours, dtype=np.float32)
        lumas_arr = np.array(lumas, dtype=np.float32)

        problem = validate_embeddings(ids, embeddings, colours_arr, lumas_arr)
        if problem:
            raise RuntimeError(f"catalog embeddings are not usable ({problem}); cache not written")

        self._product_ids = ids
        self._embeddings = embeddings
        self._colours = colours_arr
        self._lumas = lumas_arr
        self._persist_cache(products, allow_replace=allow_replace)

    def _persist_cache(self, products, *, allow_replace: bool = False) -> None:
        """Save what was just built, unless doing so would damage a good cache."""
        new_ids = {int(i) for i in self._product_ids.tolist()}
        existing = read_cache_summary(self._cache_path) if self._cache_path.exists() else None
        if existing and not allow_replace and not may_replace(existing["ids"], new_ids):
            logger.warning(
                "RecommendationService: this catalogue (%d products) covers only %d%% of the %d products in the "
                "existing cache %s, so the cache was NOT overwritten (the new embeddings are used for this run only).",
                len(new_ids), round(100 * len(existing["ids"] & new_ids) / len(existing["ids"])),
                existing["count"], self._cache_path.name,
            )
            return
        try:
            write_cache_atomic(
                self._cache_path,
                product_ids=self._product_ids,
                embeddings=self._embeddings,
                colours=self._colours,
                lumas=self._lumas,
                version=np.array(_CACHE_VERSION),
                fingerprint=np.array(catalogue_fingerprint((p.id, p.image_url) for p in products)),
                built_at=np.array(datetime.now(timezone.utc).isoformat(timespec="seconds")),
                model=np.array("ViT-B-32/laion2b_s34b_b79k"),
            )
            logger.info("RecommendationService: cached %d embeddings to %s", len(self._product_ids), self._cache_path)
        except OSError as exc:
            # The cache is only an optimisation; the embeddings are in memory.
            logger.warning("RecommendationService: could not write the cache (%s) — continuing without it.", exc)

    def _try_load_cache(self, expected_count: int) -> bool:
        if not self._cache_path.exists():
            return False
        try:
            with open(self._cache_path, "rb") as fh, np.load(fh) as data:
                return self._accept_cache(data, expected_count)
        except Exception as exc:
            logger.warning("RecommendationService: cache load failed, will rebuild: %s", exc)
            return False

    def _accept_cache(self, data, expected_count: int) -> bool:
        try:
            ids = data["product_ids"]
            embs = data["embeddings"]
            if len(ids) == 0 or abs(len(ids) - expected_count) > 5:
                return False
            cached = {int(x) for x in ids.tolist()}
            db = SessionLocal()
            try:
                live = {int(r[0]) for r in db.query(Product.id).all()}
            finally:
                db.close()
            if not cached or not live or len(cached & live) < max(1, int(0.8 * len(live))):
                logger.info("RecommendationService: CLIP cache IDs do not match the catalog — rebuilding.")
                return False
            if "colours" not in data or len(data["colours"]) != len(ids):
                logger.info("RecommendationService: cache predates colour data — rebuilding.")
                return False
            version = int(data["version"]) if "version" in data.files else 0
            if version != _CACHE_VERSION:
                logger.info(
                    "RecommendationService: cache colour format is v%s, need v%s — rebuilding.",
                    version, _CACHE_VERSION,
                )
                return False
            problem = validate_embeddings(ids, embs, data["colours"], data["lumas"])
            if problem:
                logger.warning("RecommendationService: cache is not usable (%s) — rebuilding.", problem)
                return False
            self._product_ids = ids
            self._embeddings = embs
            self._colours = data["colours"]
            self._lumas = data["lumas"]
            return True
        except Exception as exc:
            logger.warning("RecommendationService: cache load failed, will rebuild: %s", exc)
            return False

    def _resolve_image_path(self, image_url: str) -> Path | None:
        # image_url looks like "./assets/images/bedroom/beds/beds_modern_01.jpg"
        rel = image_url.lstrip("./")
        return _FRONTEND_ROOT / rel

    # ── Recommendation ───────────────────────────────────────────────────

    def recommend(
        self,
        room_image,
        top_k: int = 8,
        category: str | None = None,
        *,
        subcategory: str | None = None,
        max_price: float | None = None,
        color: str | None = None,
        room_size_m: tuple[float, float, float | None] | None = None,
        diverse: bool = True,
        room_style: RoomStyle | None = None,
        zone_area_cm2: float | None = None,
        zone_aspect: float | None = None,
        report: dict | None = None,
        upload_id: str | None = None,
    ) -> list[dict]:
        """room_image: PIL.Image (RGB) of the uploaded room (or a cropped placeable zone)."""
        if self._embeddings is None:
            self.ensure_catalog_embeddings()
        if self._embeddings is None or len(self._embeddings) == 0:
            return []

        room_vec = self._clip.embed_image(room_image)
        sims = self._embeddings @ room_vec  # cosine sim (vectors are unit-normalized)

        scores, breakdown = self._blend_scores(
            sims, room_style, zone_area_cm2, zone_aspect
        )
        self.remember_room(upload_id, room_vec)
        learned = self._feedback_scores(room_vec, len(sims))
        if learned is not None:
            scores = scores + W_FEEDBACK * learned
            breakdown["feedback"] = learned

        order = np.argsort(-scores)

        gate_active = (
            room_style is not None and not color
            and self._colours is not None and len(self._colours) == len(sims)
        )
        removed = {"lighting": 0, "colour": 0}
        out_of_stock = 0
        too_big_for_room = 0

        db = SessionLocal()
        try:
            results: list[dict] = []
            seen_subcats: set[str] = set()
            for row in order:
                pid = int(self._product_ids[row])
                product = db.query(Product).filter(Product.id == pid).first()
                if product is None:
                    continue
                if category and product.category != category:
                    continue
                # Hard constraints: the shopper asked for these explicitly.
                if subcategory and product.subcategory != subcategory:
                    continue
                if max_price is not None and float(product.price) > max_price:
                    continue
                if color and (product.color or "") != color:
                    continue
                if room_size_m and not fits_room(product, room_size_m):
                    too_big_for_room += 1
                    continue
                if getattr(product, "is_hidden", False):
                    continue
                if int(getattr(product, "stock", 0) or 0) <= 0:
                    # Counted only here, after the shopper's own filters, so it
                    # means "matched what you asked for but has none in stock".
                    out_of_stock += 1
                    continue
                # Checked last so the counts only cover products that would
                # otherwise have been shown.
                if gate_active:
                    ok, why = compatibility(self._colours[row], float(self._lumas[row]), room_style)
                    if not ok:
                        removed[why] += 1
                        continue
                # keep results diverse — avoid 8 near-identical sofas
                if diverse:
                    if product.subcategory in seen_subcats:
                        continue
                    seen_subcats.add(product.subcategory)

                rec = _product_as_rec(product, float(sims[row]))
                rec["match_score"] = round(float(scores[row]), 4)
                rec["match_reasons"] = {k: round(float(v[row]), 4) for k, v in breakdown.items()}
                results.append(rec)
                if len(results) >= top_k:
                    break
            if report is not None:
                report.update(removed_lighting=removed["lighting"],
                              removed_colour=removed["colour"],
                              out_of_stock=out_of_stock,
                              removed_room_size=too_big_for_room)
            if not results and sum(removed.values()) > 0:
                logger.info(
                    "RecommendationService: every candidate clashed with the room "
                    "(lighting=%d colour=%d) — returning none.",
                    removed["lighting"], removed["colour"],
                )
                return []
            if not results:
                logger.warning(
                    "RecommendationService: CLIP ranking produced 0 catalog hits "
                    "(category=%s) — falling back to live products.",
                    category,
                )
                results = _fallback_catalog(
                    db, category, top_k, subcategory=subcategory,
                    max_price=max_price, color=color, room_size_m=room_size_m,
                )
            else:
                logger.info("RecommendationService: returning %d products (category=%s)", len(results), category)
            return results
        finally:
            db.close()


    def _blend_scores(
        self,
        sims: np.ndarray,
        room_style: RoomStyle | None,
        zone_area_cm2: float | None,
        zone_aspect: float | None,
    ) -> tuple[np.ndarray, dict[str, np.ndarray]]:
        """Combine style, colour, lighting and footprint into one ranking."""
        count = len(sims)
        style = _normalise(sims)
        breakdown: dict[str, np.ndarray] = {"style": style}
        total = W_STYLE * style
        weight = W_STYLE

        if room_style is not None and self._colours is not None and len(self._colours) == count:
            colour = np.array(
                [colour_harmony_score(c, room_style) for c in self._colours],
                dtype=np.float32,
            )
            light = np.array(
                [lighting_score(l, room_style) for l in self._lumas],
                dtype=np.float32,
            )
            breakdown["colour"] = colour
            breakdown["lighting"] = light
            total = total + W_COLOUR * colour + W_LIGHT * light
            weight += W_COLOUR + W_LIGHT

        space = self._space_scores(zone_area_cm2, zone_aspect, count)
        if space is not None:
            breakdown["space"] = space
            total = total + W_SPACE * space
            weight += W_SPACE

        return total / max(weight, 1e-6), breakdown

    def _space_scores(
        self,
        zone_area_cm2: float | None,
        zone_aspect: float | None,
        count: int,
    ) -> np.ndarray | None:
        """Score how well a footprint suits the free floor."""
        has_area = bool(zone_area_cm2 and zone_area_cm2 > 0)
        has_aspect = bool(zone_aspect and zone_aspect > 0)
        if not has_area and not has_aspect:
            return None

        db = SessionLocal()
        try:
            rows = {
                int(pid): (width, depth)
                for pid, width, depth in db.query(
                    Product.id, Product.width_cm, Product.depth_cm
                ).all()
            }
        except Exception as exc:
            logger.warning("RecommendationService: footprint lookup failed: %s", exc)
            return None
        finally:
            db.close()

        ideal_coverage = 0.33
        scores = np.full(count, 0.5, dtype=np.float32)
        for i, pid in enumerate(self._product_ids):
            dims = rows.get(int(pid))
            if not dims or not dims[0] or not dims[1]:
                continue
            width, depth = float(dims[0]), float(dims[1])

            if has_area:
                coverage = (width * depth) / float(zone_area_cm2)
                scores[i] = float(
                    np.clip(1.0 - abs(coverage - ideal_coverage) / 0.8, 0.0, 1.0)
                )
            else:
                product_aspect = max(width, depth) / max(min(width, depth), 1e-6)
                # Compare in log space so "twice as elongated" is penalised the
                # same whichever way round the mismatch runs.
                mismatch = abs(np.log(product_aspect) - np.log(float(zone_aspect)))
                scores[i] = float(np.clip(1.0 - mismatch / 1.6, 0.0, 1.0))
        return scores


def _normalise(values: np.ndarray) -> np.ndarray:
    """Min-max to [0, 1]; a flat input maps to a neutral 0.5."""
    lo, hi = float(values.min()), float(values.max())
    if hi - lo < 1e-9:
        return np.full(len(values), 0.5, dtype=np.float32)
    return ((values - lo) / (hi - lo)).astype(np.float32)


def _product_as_rec(product: Product, score: float) -> dict:
    return {
        "id": product.id,
        "name": product.name,
        "category": product.category,
        "subcategory": product.subcategory,
        "price": product.price,
        "image_url": product.image_url,
        "similarity": round(float(score), 4),
        "width_cm": product.width_cm,
        "depth_cm": product.depth_cm,
        "height_cm": product.height_cm,
        "model_url": product.model_url,
        "color": product.color,
        "color_hex": product.color_hex,
        "stock": int(product.stock or 0),
    }


def fits_room(product, room_size_m: tuple[float, float, float | None]) -> bool:
    """Whether a piece can physically stand in a room of the stated size."""
    width, length, height = room_size_m
    to_m = lambda cm: float(cm) / 100.0 if cm else None   # noqa: E731
    pw, pd, ph = to_m(product.width_cm), to_m(product.depth_cm), to_m(product.height_cm)
    if pw and pd:
        if max(pw, pd) > max(width, length) or min(pw, pd) > min(width, length):
            return False
    if height and ph and ph > height:
        return False
    return True


def _fallback_catalog(
    db, category: str | None, top_k: int, *,
    subcategory: str | None = None, max_price: float | None = None,
    color: str | None = None,
    room_size_m: tuple[float, float, float | None] | None = None,
) -> list[dict]:
    """Plain catalogue rows when ranking produced nothing."""
    q = db.query(Product).filter(Product.is_hidden.is_(False), Product.stock > 0)
    if category:
        q = q.filter(Product.category == category)
    if subcategory:
        q = q.filter(Product.subcategory == subcategory)
    if max_price is not None:
        q = q.filter(Product.price <= max_price)
    if color:
        q = q.filter(Product.color == color)
    rows = q.order_by(Product.id).all()
    if room_size_m:
        rows = [p for p in rows if fits_room(p, room_size_m)]
    rows = rows[:top_k]
    if not rows:
        return []
    return [_product_as_rec(p, 0.0) for p in rows]
