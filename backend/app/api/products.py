"""Store routes — backed by PostgreSQL."""

import logging
import re

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.db.models import Product
from app.db.session import get_db

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/products", tags=["store"])


def _visible():
    """Hidden products stay in the database but leave the storefront."""
    return Product.is_hidden.is_(False)


class ProductOut(BaseModel):
    id: int
    name: str
    category: str
    subcategory: str
    price: float
    tags: list[str]
    image_url: str
    model_url: str | None = None
    width_cm: float | None = None
    depth_cm: float | None = None
    height_cm: float | None = None
    #: verified | model_measured | estimated | manual (app/data/dimensions.py)
    dims_source: str | None = None
    color: str | None = None
    color_hex: str | None = None
    material: str | None = None
    style: str | None = None
    #: 3D model source and licence, for attribution on the product page.
    source: str | None = None
    license: str | None = None
    #: Units on hand. Exposed so the storefront can refuse to add an
    #: out-of-stock item to the cart rather than failing at checkout.
    stock: int = 0

    model_config = {"from_attributes": True}


@router.get("/categories", response_model=list[str], summary="List all product categories")
def list_categories(db: Session = Depends(get_db)):
    rows = (db.query(Product.category).filter(_visible())
            .distinct().order_by(Product.category).all())
    return sorted(r[0] for r in rows)


@router.get("/subcategories", response_model=list[dict],
            summary="List furniture types, optionally within a room")
def list_subcategories(
    category: str | None = Query(default=None, description="Limit to one room"),
    db: Session = Depends(get_db),
):
    """Furniture types present in the catalogue."""
    query = db.query(Product.subcategory, func.count(Product.id)).filter(_visible())
    if category:
        query = query.filter(Product.category == category)

    rows = query.group_by(Product.subcategory).order_by(Product.subcategory).all()
    return [
        {
            "value": value,
            "label": re.sub(r"\bTv\b", "TV", value.replace("_", " ").title()),
            "count": count,
        }
        for value, count in rows if value
    ]


@router.get("/colors", response_model=list[dict],
            summary="List colours present, optionally within a room and type")
def list_colors(
    category: str | None = Query(default=None, description="Limit to one room"),
    subcategory: str | None = Query(default=None, description="Limit to one furniture type"),
    db: Session = Depends(get_db),
):
    """Colours actually in the catalogue, with a swatch and a count."""
    query = db.query(Product.color, Product.color_hex).filter(_visible())
    if category:
        query = query.filter(Product.category == category)
    if subcategory:
        query = query.filter(Product.subcategory == subcategory)

    buckets: dict[str, list[str]] = {}
    for color, color_hex in query.all():
        if color:
            buckets.setdefault(color, []).append(color_hex or "#BBBBBB")

    return [
        {
            "value": name,
            "label": name,
            "hex": sorted(hexes)[len(hexes) // 2],
            "count": len(hexes),
        }
        # Most-stocked first: the colours a shopper is most likely to want
        # are the ones the catalogue actually has depth in.
        for name, hexes in sorted(buckets.items(), key=lambda kv: (-len(kv[1]), kv[0]))
    ]


@router.get("", response_model=list[ProductOut], summary="List all products")
def list_products(
    category: str | None = Query(default=None, description="Filter by category"),
    q: str | None = Query(default=None, description="Search by furniture name or room type"),
    color: str | None = Query(default=None, description="Filter by colour bucket"),
    db: Session = Depends(get_db),
):
    """Products, optionally narrowed by category and by a search term."""
    query = db.query(Product).filter(_visible())
    if category:
        query = query.filter(Product.category == category)
    if color:
        query = query.filter(Product.color == color)

    for term in _search_terms(q):
        # Terms are ANDed so each one narrows: "wood bed" means both words,
        # which is what a second word is for.
        like = f"%{term}%"
        clauses = [
            func.lower(Product.name).like(like),
            func.lower(Product.category).like(like),
            # Subcategories are stored with underscores ("coffee_tables"),
            # and nobody types those, so they are matched with spaces too.
            func.lower(Product.subcategory).like(like),
            func.lower(func.replace(Product.subcategory, "_", " ")).like(like),
        ]
        query = query.filter(or_(*clauses))
    return query.order_by(Product.id).all()


#: Longer than this and a query is almost certainly a paste, not a search.
_MAX_SEARCH_LEN = 80


def _search_terms(raw: str | None) -> list[str]:
    """Lower-cased words from a query, ignoring noise."""
    if not raw:
        return []
    return [w for w in raw.strip().lower()[:_MAX_SEARCH_LEN].split() if len(w) > 1]


@router.get("/{product_id}", response_model=ProductOut, summary="Get a single product by ID")
def get_product(product_id: int, db: Session = Depends(get_db)):
    # ids are 32-bit in the database; a bigger number would make PostgreSQL
    # raise "integer out of range" (HTTP 500) instead of simply not matching.
    if not 1 <= product_id <= 2_147_483_647:
        raise HTTPException(status_code=404, detail=f"Product '{product_id}' not found.")
    product = db.query(Product).filter(Product.id == product_id, _visible()).first()
    if product is None:
        raise HTTPException(status_code=404, detail=f"Product '{product_id}' not found.")
    return product
