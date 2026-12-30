"""Turn a folder of 3D models into catalog products."""

from __future__ import annotations

import hashlib
import json
import math
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.cv.glb_geometry import mesh_dimensions_cm  # noqa: E402
from app.data.furniture_types import (  # noqa: E402
    clean_name,
    looks_unnamed,
    price_for,
    slugify,
    type_for,
)
from app.cv.glb_io import apply_scene_scale, apply_scene_transform, read_glb, repair_materials, write_glb  # noqa: E402

_FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
DROP_ROOT = _FRONTEND / "assets" / "images"
MODELS_ROOT = _FRONTEND / "assets" / "models"
MANIFEST = Path(__file__).resolve().parents[1] / "storage" / "catalog_manifest.json"

#: Folders under the drop root that are not furniture.
_IGNORED_FOLDERS = {"icons", "thumbnails", "models_3d"}

#: Below this the mesh is already the right size and is copied unchanged.
MIN_CORRECTION = 0.02


def _best_uniform_scale(
    mesh_cm: tuple[float, float, float], target_cm: tuple[float, float, float]
) -> float:
    """Uniform scale fitting `mesh_cm` to `target_cm` across all three axes."""
    logs = [math.log(t / m) for m, t in zip(mesh_cm, target_cm) if m > 0 and t > 0]
    return math.exp(sum(logs) / len(logs)) if logs else 1.0


def _drop_folders() -> list[tuple[str, Path]]:
    """Every folder that holds models, as (key, path), in a stable order."""
    found: list[tuple[str, Path]] = []
    for folder in sorted(DROP_ROOT.rglob("*")):
        if not folder.is_dir():
            continue
        rel = folder.relative_to(DROP_ROOT)
        if rel.parts[0].lower() in _IGNORED_FOLDERS:
            continue
        if any(folder.glob("*.glb")):
            found.append((rel.as_posix().lower(), folder))
    return found


def _needs_quarter_turn(dims: tuple[float, float, float],
                        expected: tuple[float, float, float]) -> bool:
    """Whether a mesh's long floor side runs the wrong way for its type."""
    mesh_ratio = dims[0] / dims[1]
    type_ratio = expected[0] / expected[1]
    elongated = 1.3
    if type_ratio >= elongated and mesh_ratio <= 1 / elongated:
        return True
    if type_ratio <= 1 / elongated and mesh_ratio >= elongated:
        return True
    return False


def _unique(slug: str, taken: set[str]) -> str:
    """Keep slugs distinct."""
    if slug not in taken:
        taken.add(slug)
        return slug
    index = 2
    while f"{slug}-{index}" in taken:
        index += 1
    unique = f"{slug}-{index}"
    taken.add(unique)
    return unique


def build() -> list[dict]:
    if MODELS_ROOT.exists():
        shutil.rmtree(MODELS_ROOT)
    MODELS_ROOT.mkdir(parents=True, exist_ok=True)

    products: list[dict] = []
    taken: set[str] = set()
    skipped: list[str] = []
    unnamed: list[str] = []
    turned: list[str] = []
    black_fixed: list[str] = []

    folders = _drop_folders()
    if not folders:
        print(f"no furniture folders under {DROP_ROOT}")
        return []

    seen_content: dict[str, str] = {}   # content hash -> first path it appeared at
    duplicates: list[str] = []

    for folder_key, folder in folders:
        models = sorted(folder.glob("*.glb"))
        print(f"\n=== {folder_key} ({len(models)} models) ===")
        print(f"{'source':44}{'type':13}{'scale':>7}  {'-> w x d x h cm':>22}{'price':>10}")
        print("-" * 100)

        for source in models:
            # The same mesh filed twice must become one product, not two that
            # compete for the same slot in every result list.
            digest = hashlib.md5(source.read_bytes()).hexdigest()
            if digest in seen_content:
                duplicates.append(f"{folder_key}/{source.name}  (same file as {seen_content[digest]})")
                continue
            seen_content[digest] = f"{folder_key}/{source.name}"

            furniture = type_for(folder_key, source.stem)
            if furniture is None:
                skipped.append(f"{folder_key}/{source.name}: no matching furniture type")
                continue

            dims = mesh_dimensions_cm(source)
            if dims is None or min(dims) <= 0:
                skipped.append(f"{folder_key}/{source.name}: unreadable geometry")
                continue

            name = clean_name(source.stem)
            if looks_unnamed(name):
                unnamed.append(f"{folder_key}/{source.name}")
                name = f"{furniture.label} {len(products) + 1:02d}"
            slug = _unique(slugify(name), taken)
            out_dir = MODELS_ROOT / furniture.subcategory
            out_dir.mkdir(parents=True, exist_ok=True)
            out_path = out_dir / f"{slug}.glb"

            yaw = 0.0
            if (furniture.auto_orient or folder_key.startswith("v2/")) and \
                    _needs_quarter_turn(dims, furniture.size_cm):
                yaw = 90.0
                dims = (dims[1], dims[0], dims[2])      # sized as it will be seen
                turned.append(f"{folder_key}/{source.name}")

            scale = _best_uniform_scale(dims, furniture.size_cm)
            try:
                gltf, binary = read_glb(source)
                repaired = repair_materials(gltf)
                if repaired:
                    black_fixed.append(f"{folder_key}/{source.name}")
                if abs(scale - 1.0) < MIN_CORRECTION and not yaw and not repaired:
                    out_path.write_bytes(source.read_bytes())
                else:
                    if abs(scale - 1.0) >= MIN_CORRECTION or yaw:
                        gltf = apply_scene_transform(gltf, scale, yaw)
                    write_glb(out_path, gltf, binary)
            except Exception as exc:
                skipped.append(f"{folder_key}/{source.name}: {exc}")
                continue

            final = tuple(round(d * scale, 1) for d in dims)
            price = price_for(furniture, final)
            products.append({
                "slug": slug,
                "name": name,
                "type": furniture.label,
                "subcategory": furniture.subcategory,
                "category": furniture.category,
                "price": price,
                # (x, z, y) -> the shopper's width, depth and height.
                "width_cm": final[0],
                "depth_cm": final[1],
                "height_cm": final[2],
                "model_url": f"./assets/models/{furniture.subcategory}/{slug}.glb",
                "source_file": f"{folder_key}/{source.name}",
            })
            print(
                f"{source.name[:42]:44}{furniture.label:13}{scale:7.3f}  "
                f"{final[0]:7.0f} x{final[1]:5.0f} x{final[2]:5.0f}{price:10,.0f}"
            )

    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST.write_text(json.dumps(products, indent=2), encoding="utf-8")

    print(f"\n{len(products)} products written to {MANIFEST}")
    print(f"models under {MODELS_ROOT}")
    if turned:
        print(f"\n{len(turned)} model(s) turned 90 degrees to run the right way for their type:")
        for line in turned:
            print(f"  {line}")
    if black_fixed:
        print(f"\n{len(black_fixed)} model(s) had an unset metal level that renders black; set to non-metal:")
        for line in black_fixed:
            print(f"  {line}")
    if duplicates:
        print(f"\n{len(duplicates)} duplicate file(s) left out:")
        for line in duplicates:
            print(f"  {line}")
    if skipped:
        print(f"\nskipped {len(skipped)}:")
        for line in skipped:
            print(f"  {line}")
    if unnamed:
        print(
            f"\n{len(unnamed)} model(s) had no usable name and were given a "
            "placeholder — rename the source file and re-run:"
        )
        for line in unnamed:
            print(f"  {line}")
    return products


if __name__ == "__main__":
    raise SystemExit(0 if build() else 1)
