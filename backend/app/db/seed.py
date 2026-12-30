"""Seeds the `products` table from the catalog manifest."""

import json
import os
from pathlib import Path

from sqlalchemy import inspect, text

from app.data.colors import from_thumbnail
from app.data.dimensions import DIMS_ESTIMATED, DIMS_MODEL_MEASURED, source_for_manifest_entry
from app.db.models import Product
from app.db.session import Base, SessionLocal, engine

MANIFEST = Path(__file__).resolve().parents[2] / "storage" / "catalog_manifest.json"
ABO_MANIFEST = MANIFEST.with_name("abo_manifest.json")

_THUMBNAIL_PREFIX = "./assets/thumbnails/"

_FRONTEND = Path(__file__).resolve().parents[3] / "frontend"


def ensure_dimension_columns() -> None:
    """Add dimension/model columns on existing DBs (create_all will not ALTER)."""
    inspector = inspect(engine)
    if "products" not in inspector.get_table_names():
        return
    existing = {col["name"] for col in inspector.get_columns("products")}
    with engine.begin() as conn:
        for col in ("width_cm", "depth_cm", "height_cm"):
            if col not in existing:
                conn.execute(text(f"ALTER TABLE products ADD COLUMN {col} DOUBLE PRECISION"))
        if "model_url" not in existing:
            conn.execute(text("ALTER TABLE products ADD COLUMN model_url TEXT"))
        if "color" not in existing:
            conn.execute(text("ALTER TABLE products ADD COLUMN color VARCHAR(30)"))
        if "color_hex" not in existing:
            conn.execute(text("ALTER TABLE products ADD COLUMN color_hex VARCHAR(7)"))
        if "stock" not in existing:
            conn.execute(text("ALTER TABLE products ADD COLUMN stock INTEGER"))
        # Backfill before tightening: an existing row with NULL stock would
        # fail the NOT NULL constraint otherwise.
        conn.execute(text("UPDATE products SET stock = 0 WHERE stock IS NULL"))
        conn.execute(text(
            "ALTER TABLE products ALTER COLUMN stock SET DEFAULT 0"))
        conn.execute(text(
            "ALTER TABLE products ALTER COLUMN stock SET NOT NULL"))
        # Asset metadata for the ABO models; nullable, so existing rows are
        # untouched and simply have no recorded material, style or source.
        for col, sql_type in (("material", "VARCHAR(40)"), ("style", "VARCHAR(40)"),
                              ("source", "VARCHAR(60)"), ("license", "VARCHAR(30)")):
            if col not in existing:
                conn.execute(text(f"ALTER TABLE products ADD COLUMN {col} {sql_type}"))
        if "is_hidden" not in existing:
            conn.execute(text(
                "ALTER TABLE products ADD COLUMN is_hidden BOOLEAN NOT NULL DEFAULT false"))
        if "dims_source" not in existing:
            conn.execute(text("ALTER TABLE products ADD COLUMN dims_source VARCHAR(20)"))
        conn.execute(text(
            "UPDATE products SET dims_source = CASE "
            f"WHEN source = 'Amazon Berkeley Objects' THEN '{DIMS_MODEL_MEASURED}' "
            f"ELSE '{DIMS_ESTIMATED}' END "
            "WHERE dims_source IS NULL AND width_cm IS NOT NULL "
            "AND depth_cm IS NOT NULL AND height_cm IS NOT NULL"))


def ensure_order_columns() -> None:
    """Add order columns on existing DBs (create_all will not ALTER)."""
    inspector = inspect(engine)
    if "orders" not in inspector.get_table_names():
        return
    existing = {col["name"] for col in inspector.get_columns("orders")}
    with engine.begin() as conn:
        if "shipping_address" not in existing:
            conn.execute(text("ALTER TABLE orders ADD COLUMN shipping_address TEXT"))
        if "payment_status" not in existing:
            conn.execute(text("ALTER TABLE orders ADD COLUMN payment_status VARCHAR(20) NOT NULL DEFAULT 'unpaid'"))
            conn.execute(text("UPDATE orders SET payment_status = 'cod' WHERE payment_method = 'cod'"))
        if "payment_reference" not in existing:
            conn.execute(text("ALTER TABLE orders ADD COLUMN payment_reference VARCHAR(60)"))
        if "discount_code" not in existing:
            conn.execute(text("ALTER TABLE orders ADD COLUMN discount_code VARCHAR(32)"))
        if "discount_amount" not in existing:
            conn.execute(text("ALTER TABLE orders ADD COLUMN discount_amount NUMERIC(12,2)"))
        if "phone_verified" not in existing:
            conn.execute(text("ALTER TABLE orders ADD COLUMN phone_verified BOOLEAN NOT NULL DEFAULT false"))
        if "phone_verified_at" not in existing:
            conn.execute(text("ALTER TABLE orders ADD COLUMN phone_verified_at TIMESTAMPTZ"))


def ensure_order_indexes(eng=None) -> str:
    """Make a Safepay payment belong to one order, in the database itself."""
    eng = eng or engine
    inspector = inspect(eng)
    if "orders" not in inspector.get_table_names():
        return "no_table"
    if any(ix["name"] == INDEX_SAFEPAY_REFERENCE for ix in inspector.get_indexes("orders")):
        return "exists"
    with eng.begin() as conn:
        dupes = conn.execute(text(
            "SELECT count(*) FROM (SELECT payment_reference FROM orders "
            "WHERE payment_method = 'safepay' AND payment_reference IS NOT NULL "
            "GROUP BY payment_reference HAVING count(*) > 1) d")).scalar()
        if dupes:
            print(f"[WARN] {dupes} Safepay payment reference(s) are on more than one order; "
                  f"the unique index {INDEX_SAFEPAY_REFERENCE} was NOT created. Resolve them by hand first.")
            return "skipped"
        conn.execute(text(
            f"CREATE UNIQUE INDEX IF NOT EXISTS {INDEX_SAFEPAY_REFERENCE} ON orders (payment_reference) "
            "WHERE payment_method = 'safepay' AND payment_reference IS NOT NULL"))
    return "created"


INDEX_SAFEPAY_REFERENCE = "uq_orders_safepay_reference"


def load_manifest() -> list[dict]:
    if not MANIFEST.exists():
        raise FileNotFoundError(
            f"{MANIFEST} not found — run `python -m scripts.build_catalog` first."
        )
    entries = json.loads(MANIFEST.read_text(encoding="utf-8"))
    if ABO_MANIFEST.exists():
        entries += json.loads(ABO_MANIFEST.read_text(encoding="utf-8"))
    return entries


def build_products(entries: list[dict]) -> tuple[list[dict], list[str]]:
    """Turn manifest entries into rows, skipping any without a thumbnail."""
    rows: list[dict] = []
    missing: list[str] = []
    for entry in entries:
        thumbnail = f"{_THUMBNAIL_PREFIX}{entry['subcategory']}/{entry['slug']}.png"
        thumbnail_path = _FRONTEND / thumbnail.lstrip("./")
        if not thumbnail_path.exists():
            missing.append(entry["slug"])
            continue
        # Read here rather than in build_catalog: the colour comes from the
        # render, and the render is produced after the catalogue is built.
        colour = from_thumbnail(thumbnail_path)
        rows.append({
            "color": colour.name if colour else None,
            "color_hex": colour.hex if colour else None,
            "name": entry["name"],
            "category": entry["category"],
            "subcategory": entry["subcategory"],
            "price": float(entry["price"]),
            "tags": [entry["subcategory"], entry["type"].lower(), "3d"],
            "image_url": thumbnail,
            "width_cm": float(entry["width_cm"]),
            "depth_cm": float(entry["depth_cm"]),
            "height_cm": float(entry["height_cm"]),
            "dims_source": source_for_manifest_entry(entry),
            "model_url": entry["model_url"],
            # Only the ABO manifest carries these; the original catalogue
            # leaves them null rather than guessed.
            "material": entry.get("material"),
            "style": entry.get("style"),
            "source": entry.get("source"),
            "license": entry.get("license"),
        })
    return rows, missing


def seed(reset: bool = False) -> int:
    """Load the manifest into `products`."""
    Base.metadata.create_all(bind=engine)
    ensure_dimension_columns()

    rows, missing = build_products(load_manifest())
    if missing:
        print(
            f"warning: {len(missing)} product(s) have no thumbnail and were skipped — "
            "run `python -m scripts.render_thumbnails_browser`:"
        )
        for slug in missing[:10]:
            print(f"  {slug}")

    db = SessionLocal()
    try:
        if reset:
            db.execute(text("TRUNCATE TABLE products RESTART IDENTITY CASCADE"))
            db.commit()
            if "search_path" not in str(engine.url.query):
                cache = Path(
                    os.environ.get("ROOMFIT_CLIP_CACHE")
                    or Path(__file__).resolve().parents[2] / "storage" / "clip_cache.npz"
                )
                cache.unlink(missing_ok=True)

        if not reset:
            have = {url for (url,) in db.query(Product.model_url).all() if url}
            rows = [r for r in rows if r["model_url"] not in have]

        db.bulk_insert_mappings(Product, rows)
        db.commit()
        return len(rows)
    finally:
        db.close()


if __name__ == "__main__":
    import sys

    reset = "--reset" in sys.argv[1:]
    if reset:
        print("--reset: every product row, stock count and product id will be replaced.")
    count = seed(reset=reset)
    print(f"{'Seeded' if reset else 'Added'} {count} product(s) from {MANIFEST}")
