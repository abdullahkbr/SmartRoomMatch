"""The CLIP catalogue-embedding cache must never be damaged by a build."""
from __future__ import annotations

import importlib
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from app.services import recommendation_service as rs

DIM = rs.EMBEDDING_DIM


class FakeClip:
    """Deterministic unit-length embeddings, one per image."""

    def __init__(self, fail=False):
        self.fail, self.calls = fail, 0

    def embed_images(self, images, batch_size=32):
        self.calls += 1
        if self.fail:
            raise RuntimeError("model exploded")
        rng = np.random.default_rng(len(images))
        v = rng.normal(size=(len(images), DIM)).astype(np.float32)
        return v / np.linalg.norm(v, axis=1, keepdims=True)


class Row(SimpleNamespace):
    """A product that also reads like a one-column query row (row[0] is the id)."""

    def __getitem__(self, i):
        return self.id


class FakeSession:
    def __init__(self, products):
        self._products = products

    def query(self, *_):
        return self

    def order_by(self, *_):
        return self

    def all(self):
        return list(self._products)

    def filter(self, *_):
        return self

    def close(self):
        pass


@pytest.fixture
def world(tmp_path, monkeypatch):
    """A tiny frontend with real image files, a way to set the catalogue, and a cache path."""
    front = tmp_path / "frontend"
    (front / "img").mkdir(parents=True)
    monkeypatch.setattr(rs, "_FRONTEND_ROOT", front)
    state = SimpleNamespace(products=[])
    monkeypatch.setattr(rs, "SessionLocal", lambda: FakeSession(state.products))

    def catalogue(ids, with_images=True):
        out = []
        for i in ids:
            if with_images:
                Image.new("RGB", (64, 64), (40 + i % 200, 90, 160)).save(front / "img" / f"p{i}.png")
            out.append(Row(id=i, image_url=f"./img/p{i}.png"))
        state.products = out
        return out

    def service(clip=None):
        return rs.RecommendationService(clip or FakeClip(), cache_path=tmp_path / "clip_cache.npz")

    return SimpleNamespace(catalogue=catalogue, service=service, cache=tmp_path / "clip_cache.npz", tmp=tmp_path)


def _populate(world, n=20):
    world.catalogue(range(1, n + 1))
    s = world.service()
    s.ensure_catalog_embeddings()
    assert world.cache.exists()
    return world.cache.read_bytes()


# ── Protection ─────────────────────────────────────────────────────────────

def test_an_empty_catalogue_does_not_overwrite_a_populated_cache(world):
    before = _populate(world)
    world.catalogue([])
    s = world.service()
    s.ensure_catalog_embeddings()
    assert world.cache.read_bytes() == before
    assert len(s._product_ids) == 0                     # in memory it is simply empty


def test_a_catalogue_without_readable_images_does_not_overwrite_the_cache(world):
    before = _populate(world)
    world.catalogue(range(1, 4), with_images=False)     # test rows whose pictures do not exist
    (world.tmp / "frontend" / "img").joinpath("p1.png").unlink(missing_ok=True)
    world.service().ensure_catalog_embeddings()
    assert world.cache.read_bytes() == before


def test_a_small_test_catalogue_cannot_overwrite_the_normal_cache_but_still_works_in_memory(world):
    before = _populate(world, 20)
    world.catalogue([1, 2, 3])                          # three test products with real pictures
    s = world.service()
    s.ensure_catalog_embeddings()
    assert world.cache.read_bytes() == before           # file untouched
    assert s._embeddings.shape == (3, DIM)              # the run itself still has its embeddings
    again = world.service()
    world.catalogue(range(1, 21))
    again.ensure_catalog_embeddings()                   # the real catalogue still loads from the intact cache
    assert again._embeddings.shape == (20, DIM) and again._clip.calls == 0


def test_a_failed_build_preserves_the_previous_cache(world):
    before = _populate(world)
    s = world.service(FakeClip(fail=True))
    with pytest.raises(RuntimeError, match="exploded"):
        s.ensure_catalog_embeddings(force=True)
    assert world.cache.read_bytes() == before
    assert not list(world.tmp.glob("*.tmp-*"))


def test_invalid_embeddings_are_never_written(world):
    before = _populate(world)

    class Bad(FakeClip):
        def embed_images(self, images, batch_size=32):
            return np.full((len(images), DIM), np.nan, dtype=np.float32)
    with pytest.raises(RuntimeError, match="not usable"):
        world.service(Bad()).ensure_catalog_embeddings(force=True)
    assert world.cache.read_bytes() == before


def test_an_interrupted_write_leaves_the_old_cache_and_no_partial_file(world, monkeypatch):
    before = _populate(world)
    real_savez = np.savez

    def dying_savez(fh, **arrays):
        fh.write(b"PARTIAL-GARBAGE")
        raise OSError("disk full")
    monkeypatch.setattr(np, "savez", dying_savez)
    s = world.service()
    world.catalogue(range(1, 21))
    s.ensure_catalog_embeddings(force=True)             # the write fails; the run carries on
    monkeypatch.setattr(np, "savez", real_savez)
    assert world.cache.read_bytes() == before
    assert not list(world.tmp.glob("*.tmp-*"))
    assert s._embeddings.shape == (20, DIM)


def test_a_corrupt_cache_is_replaced_by_a_good_one(world):
    world.cache.write_bytes(b"this is not an npz file")
    world.catalogue(range(1, 11))
    s = world.service()
    s.ensure_catalog_embeddings()
    summary = rs.read_cache_summary(world.cache)
    assert summary and summary["count"] == 10
    assert rs.validate_embeddings(s._product_ids, s._embeddings, s._colours, s._lumas) is None


def test_the_empty_cache_left_by_the_incident_is_replaced_by_the_real_catalogue(world):
    """The exact state found on disk: a valid .npz with zero products. Nothing to protect, so a real build replaces it."""
    np.savez(world.cache, product_ids=np.array([], dtype=int), embeddings=np.zeros((0, DIM)),
             colours=np.zeros((0, 3), dtype=np.float32), lumas=np.zeros(0, dtype=np.float32), version=np.array(rs._CACHE_VERSION))
    world.catalogue(range(1, 31))
    world.service().ensure_catalog_embeddings()
    assert rs.read_cache_summary(world.cache)["count"] == 30


def test_a_truncated_cache_is_handled(world):
    good = _populate(world, 12)
    world.cache.write_bytes(good[: len(good) // 3])
    s = world.service()
    s.ensure_catalog_embeddings()
    assert rs.read_cache_summary(world.cache)["count"] == 12


def test_a_cache_with_the_wrong_shape_is_rebuilt_not_trusted(world):
    world.catalogue(range(1, 11))
    np.savez(world.cache, product_ids=np.arange(1, 11), embeddings=np.ones((10, 7), dtype=np.float32),
             colours=np.zeros((10, 3), dtype=np.float32), lumas=np.zeros(10, dtype=np.float32), version=np.array(rs._CACHE_VERSION))
    clip = FakeClip()
    s = world.service(clip)
    s.ensure_catalog_embeddings()
    assert clip.calls == 1 and s._embeddings.shape == (10, DIM)


# ── Normal behaviour is unchanged ──────────────────────────────────────────

def test_a_valid_cache_loads_without_running_the_model(world):
    _populate(world, 15)
    clip = FakeClip()
    s = world.service(clip)
    s.ensure_catalog_embeddings()
    assert clip.calls == 0 and s._embeddings.shape == (15, DIM) and len(s._product_ids) == 15


def test_a_first_run_builds_and_saves(world):
    world.catalogue(range(1, 8))
    clip = FakeClip()
    world.service(clip).ensure_catalog_embeddings()
    assert clip.calls == 1 and rs.read_cache_summary(world.cache)["count"] == 7


def test_a_legitimately_grown_catalogue_replaces_the_cache(world):
    _populate(world, 20)
    world.catalogue(range(1, 31))                       # 10 products added: the old 20 are all still there
    clip = FakeClip()
    s = world.service(clip)
    s.ensure_catalog_embeddings(force=True)
    assert rs.read_cache_summary(world.cache)["count"] == 30


def test_replacing_a_populated_cache_with_a_different_catalogue_needs_an_explicit_flag(world):
    _populate(world, 20)
    world.catalogue(range(101, 111))
    world.service().ensure_catalog_embeddings()
    assert rs.read_cache_summary(world.cache)["count"] == 20
    world.service().ensure_catalog_embeddings(allow_replace=True)
    assert rs.read_cache_summary(world.cache)["ids"] == set(range(101, 111))


# ── Metadata ───────────────────────────────────────────────────────────────

def test_the_cache_records_which_catalogue_it_was_built_from(world):
    products = world.catalogue(range(1, 6))
    world.service().ensure_catalog_embeddings()
    summary = rs.read_cache_summary(world.cache)
    assert summary["fingerprint"] == rs.catalogue_fingerprint((p.id, p.image_url) for p in products)
    assert summary["built_at"].startswith("20") and summary["count"] == 5
    data = np.load(world.cache)
    assert str(data["model"]).startswith("ViT-B-32") and int(data["version"]) == rs._CACHE_VERSION


def test_the_fingerprint_depends_on_the_catalogue_not_its_order():
    a = [(1, "./a.png"), (2, "./b.png")]
    assert rs.catalogue_fingerprint(a) == rs.catalogue_fingerprint(reversed(a))
    assert rs.catalogue_fingerprint(a) != rs.catalogue_fingerprint([(1, "./a.png"), (2, "./c.png")])
    assert rs.catalogue_fingerprint(a) != rs.catalogue_fingerprint([(1, "./a.png")])


def test_an_old_cache_without_metadata_still_loads(world):
    _populate(world, 12)
    old = {k: np.load(world.cache)[k] for k in ("product_ids", "embeddings", "colours", "lumas", "version")}
    np.savez(world.cache, **old)                        # the pre-metadata format
    clip = FakeClip()
    s = world.service(clip)
    s.ensure_catalog_embeddings()
    assert clip.calls == 0 and rs.read_cache_summary(world.cache)["fingerprint"] is None


@pytest.mark.parametrize("ids,emb,col,luma,why", [
    ([], np.zeros((0, DIM)), [], [], "no products"),
    ([1, 2], np.ones((2, 7)), [0, 0], [0, 0], "shape"),
    ([1, 1], np.eye(2, DIM), [0, 0], [0, 0], "duplicate"),
    ([1, 2], np.eye(2, DIM), [0], [0, 0], "colour"),
    ([1, 2], np.full((2, DIM), np.nan), [0, 0], [0, 0], "NaN"),
    ([1, 2], np.ones((2, DIM)) * 5, [0, 0], [0, 0], "unit length"),
])
def test_validation_catches_unusable_embeddings(ids, emb, col, luma, why):
    assert rs.validate_embeddings(ids, emb, col, luma) is not None, why


def test_validation_accepts_a_sound_cache():
    e = np.eye(3, DIM, dtype=np.float32)
    assert rs.validate_embeddings([1, 2, 3], e, np.zeros((3, 3)), np.zeros(3)) is None


# ── Where the cache lives ──────────────────────────────────────────────────

def test_an_environment_variable_points_a_process_at_its_own_cache(tmp_path, monkeypatch):
    monkeypatch.setenv("ROOMFIT_CLIP_CACHE", str(tmp_path / "elsewhere.npz"))
    try:
        reloaded = importlib.reload(rs)
        assert reloaded._CACHE_PATH == tmp_path / "elsewhere.npz"
    finally:
        monkeypatch.delenv("ROOMFIT_CLIP_CACHE")
        importlib.reload(rs)
    assert rs._CACHE_PATH.name == "clip_cache.npz" and rs._CACHE_PATH.parent.name == "storage"


# ── The real catalogue (real product list and images, fake embedder, temp output) ─

def test_the_real_catalogue_builds_a_complete_cache(tmp_path, monkeypatch):
    from app.db import seed
    rows, missing = seed.build_products(seed.load_manifest())
    assert not missing and len(rows) == 293, (len(rows), missing[:3])
    products = [Row(id=i + 1, image_url=r["image_url"]) for i, r in enumerate(rows)]
    monkeypatch.setattr(rs, "SessionLocal", lambda: FakeSession(products))
    cache = tmp_path / "clip_cache.npz"
    s = rs.RecommendationService(FakeClip(), cache_path=cache)
    s.ensure_catalog_embeddings()
    summary = rs.read_cache_summary(cache)
    assert summary["count"] == 293 and summary["ids"] == set(range(1, 294))
    data = np.load(cache)
    assert data["embeddings"].shape == (293, DIM) and data["colours"].shape == (293, 3) and data["lumas"].shape == (293,)
    assert rs.validate_embeddings(data["product_ids"], data["embeddings"], data["colours"], data["lumas"]) is None
    assert Path(rs._CACHE_PATH) != cache                 # the project's own cache was not the target
