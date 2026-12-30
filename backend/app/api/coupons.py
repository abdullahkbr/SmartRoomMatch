"""Coupon preview (UC-12): "what would this code do to this cart?"."""

from __future__ import annotations

from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.orders import OrderItemIn
from app.db.models import Coupon, Product
from app.db.session import get_db
from app.security import coupon_access
from app.services import coupons as rules

router = APIRouter(prefix="/api/coupons", tags=["store"])


class PreviewIn(BaseModel):
    code: str = Field(..., max_length=64)
    items: list[OrderItemIn] = Field(..., min_length=1, max_length=100)


class PreviewOut(BaseModel):
    code: str
    discount_type: str
    subtotal: float
    discount_amount: float
    total: float


@router.post("/preview", response_model=PreviewOut, summary="What a coupon code does to a cart")
def preview(payload: PreviewIn, request: Request, db: Session = Depends(get_db)):
    coupon_access.check(request)

    wanted: dict[int, int] = {}
    for entry in payload.items:
        wanted[entry.product_id] = wanted.get(entry.product_id, 0) + entry.quantity
    subtotal = Decimal("0.00")
    for product_id, qty in wanted.items():
        product = db.query(Product).filter(Product.id == product_id).first()
        if product is None:
            raise HTTPException(status_code=404, detail=f"Product {product_id} not found.")
        if product.is_hidden:
            raise HTTPException(status_code=409, detail=f"“{product.name}” is no longer available.")
        subtotal += rules.money(product.price) * qty

    code = rules.normalize_code(payload.code)
    coupon = db.query(Coupon).filter(Coupon.code == code).first() if code else None
    applied = rules.quote(subtotal, coupon)
    if applied is None:
        coupon_access.record_failure(request)
        raise HTTPException(status_code=400, detail=rules.INVALID_MESSAGE)
    return PreviewOut(code=applied.code, discount_type=applied.discount_type,
                      subtotal=float(applied.subtotal), discount_amount=float(applied.discount),
                      total=float(applied.total))
