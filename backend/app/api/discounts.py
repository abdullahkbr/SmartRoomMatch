"""Product discount routes."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import Product, ProductDiscount
from app.db.session import get_db
from app.security.admin_auth import require_admin
from app.services import discounts as rules

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/discounts", tags=["store"])
# The guard is on the router, so a route added here cannot be left open.
admin_router = APIRouter(prefix="/api/admin/discounts", tags=["admin"],
                         dependencies=[Depends(require_admin)])

_MAX_ID = 2_147_483_647
_EXISTS = "This product already has a discount. Edit or delete that one."


class DiscountIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: int = Field(ge=1, le=_MAX_ID)
    discount_type: str
    value: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    is_active: bool = True
    #: Dates need a timezone ("...Z" or "+05:00"), so a local time is never read as UTC.
    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None


class DiscountPatch(BaseModel):
    """Only what is sent changes. The product cannot be changed. Sending null
    for a date removes it."""
    model_config = ConfigDict(extra="forbid")

    discount_type: str | None = None
    value: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    is_active: bool | None = None
    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None


class DiscountOut(BaseModel):
    id: int
    product_id: int
    product_name: str
    product_hidden: bool
    discount_type: str
    value: float
    is_active: bool
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    #: active | inactive | scheduled | expired | not_applicable
    status: str
    original_price: float
    #: Null unless the discount applies right now.
    sale_price: float | None = None
    label: str


class ActiveOfferOut(BaseModel):
    product_id: int
    product_name: str
    discount_type: str
    value: float
    original_price: float
    sale_price: float
    saved: float
    label: str
    in_stock: bool
    ends_at: datetime | None = None


class QuoteItemIn(BaseModel):
    product_id: int = Field(ge=1, le=_MAX_ID)
    quantity: int = Field(default=1, ge=1, le=100)


class QuoteIn(BaseModel):
    items: list[QuoteItemIn] = Field(..., min_length=1, max_length=100)


class QuoteLineOut(BaseModel):
    product_id: int
    quantity: int
    original_price: float
    #: What one unit costs now.
    price: float
    label: str | None = None


class QuoteOut(BaseModel):
    lines: list[QuoteLineOut]
    subtotal: float
    discount: float
    total: float
    #: False when something in the cart can no longer be bought; placing the
    #: order then says which.
    complete: bool


def _out(discount: ProductDiscount, product: Product) -> DiscountOut:
    now = datetime.now(timezone.utc)
    offer = rules.offer_for(product.price, discount, now)
    return DiscountOut(
        id=discount.id, product_id=product.id, product_name=product.name,
        product_hidden=bool(product.is_hidden), discount_type=discount.discount_type,
        value=float(discount.value), is_active=discount.is_active,
        starts_at=discount.starts_at, ends_at=discount.ends_at,
        status=rules.status_of(discount, product.price, now),
        original_price=float(product.price),
        sale_price=float(offer.sale) if offer else None,
        label=rules.label_for(discount.discount_type, discount.value))


def _validated(price, discount_type, value, starts_at, ends_at) -> None:
    try:
        rules.validate(price, discount_type, value, starts_at, ends_at)
    except rules.DiscountError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _joined(db: Session):
    return db.query(ProductDiscount, Product).join(Product, Product.id == ProductDiscount.product_id)


def _pair(db: Session, discount_id: int):
    row = None
    if 1 <= discount_id <= _MAX_ID:
        row = _joined(db).filter(ProductDiscount.id == discount_id).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Discount not found.")
    return row[0], row[1]


@router.get("/active", response_model=list[ActiveOfferOut], summary="Discounts applying right now")
def active_discounts(db: Session = Depends(get_db)):
    rows = (_joined(db)
            .filter(ProductDiscount.is_active.is_(True), Product.is_hidden.is_(False))
            .order_by(ProductDiscount.id.desc()).all())
    now = datetime.now(timezone.utc)
    out = []
    for discount, product in rows:
        offer = rules.offer_for(product.price, discount, now)
        if offer is None:
            continue
        out.append(ActiveOfferOut(
            product_id=product.id, product_name=product.name,
            discount_type=discount.discount_type, value=float(discount.value),
            original_price=float(offer.original), sale_price=float(offer.sale),
            saved=float(offer.saved), label=offer.label,
            in_stock=int(product.stock or 0) > 0, ends_at=discount.ends_at))
    return out


@router.post("/quote", response_model=QuoteOut, summary="What this cart costs right now")
def quote_cart(payload: QuoteIn, db: Session = Depends(get_db)):
    """Read-only. Priced from the database, never from anything the browser says."""
    wanted: dict[int, int] = {}
    for entry in payload.items:
        wanted[entry.product_id] = wanted.get(entry.product_id, 0) + entry.quantity
    found = {}
    for product_id in wanted:
        product = db.query(Product).filter(Product.id == product_id).first()
        if product is not None and not product.is_hidden:
            found[product_id] = product
    offers = rules.offers_for(db, found.values())
    lines, subtotal, total = [], rules.money(0), rules.money(0)
    for product_id, product in found.items():
        qty, offer = wanted[product_id], offers.get(product_id)
        original = rules.money(product.price)
        unit = offer.sale if offer else original
        subtotal += original * qty
        total += unit * qty
        lines.append(QuoteLineOut(product_id=product_id, quantity=qty, original_price=float(original),
                                  price=float(unit), label=offer.label if offer else None))
    return QuoteOut(lines=lines, subtotal=float(subtotal), discount=float(subtotal - total),
                    total=float(total), complete=len(found) == len(wanted))


@admin_router.get("", response_model=list[DiscountOut], summary="List every discount")
def list_discounts(db: Session = Depends(get_db)):
    return [_out(d, p) for d, p in _joined(db).order_by(ProductDiscount.id.desc()).all()]


@admin_router.post("", response_model=DiscountOut, status_code=201, summary="Add a discount")
def create_discount(payload: DiscountIn, db: Session = Depends(get_db)):
    product = db.query(Product).filter(Product.id == payload.product_id).first()
    if product is None:
        raise HTTPException(status_code=404, detail=f"Product {payload.product_id} not found.")
    if db.query(ProductDiscount.id).filter(ProductDiscount.product_id == product.id).first():
        raise HTTPException(status_code=409, detail=_EXISTS)
    _validated(product.price, payload.discount_type, payload.value, payload.starts_at, payload.ends_at)
    discount = ProductDiscount(**payload.model_dump())
    db.add(discount)
    try:
        db.commit()
    except IntegrityError as exc:
        # Another request got there between the check and the insert.
        db.rollback()
        raise HTTPException(status_code=409, detail=_EXISTS) from exc
    db.refresh(discount)
    logger.info("Discount #%s added for product #%s", discount.id, product.id)
    return _out(discount, product)


@admin_router.patch("/{discount_id}", response_model=DiscountOut,
                    summary="Edit, activate or deactivate a discount")
def update_discount(discount_id: int, payload: DiscountPatch, db: Session = Depends(get_db)):
    discount, product = _pair(db, discount_id)
    data = payload.model_dump(exclude_unset=True)
    for required in ("discount_type", "value", "is_active"):
        if required in data and data[required] is None:
            del data[required]
    # Switching a discount off must always work, even one that has stopped
    # fitting its product's price. Anything else is validated as a whole.
    if data != {"is_active": False}:
        merged = {f: data.get(f, getattr(discount, f))
                  for f in ("discount_type", "value", "starts_at", "ends_at")}
        _validated(product.price, **merged)
    for field, value in data.items():
        setattr(discount, field, value)
    db.commit()
    db.refresh(discount)
    logger.info("Discount #%s updated: %s", discount.id, sorted(data))
    return _out(discount, product)


@admin_router.delete("/{discount_id}", status_code=204, summary="Remove a discount")
def delete_discount(discount_id: int, db: Session = Depends(get_db)):
    discount, _ = _pair(db, discount_id)
    db.delete(discount)
    db.commit()
    logger.info("Discount #%s deleted", discount_id)
    return None
