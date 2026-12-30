"""Order routes — guest checkout (no accounts)."""

import hmac
import logging
import re
import time
from datetime import datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import Order, Product
from app.db.session import get_db
from app.api.payments import reconcile as reconcile_safepay, safepay_enabled
from app.security.order_access import authorized_order
from app.security.rate_limit import RateLimiter, client_key, limiter_store, memory_counts
from app.services import discounts as discount_rules
from app.services import phone_verification
from app.services.mailer import send_order_confirmation
from app.services.receipt import build_receipt

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/orders", tags=["orders"])

PAYMENT_METHODS = {"cod", "safepay"}

COUPONS_CLOSED = "Coupon codes are no longer accepted. Discounts now apply automatically."

#: The order is refused when the total the shopper was shown is not the total
#: it would be placed at (a discount or a price changed in between).
PRICES_CHANGED = "Prices have changed since you opened your cart. Please check the new total."

#: Refused before anything is reserved: no (or no valid) phone verification.
PHONE_NOT_VERIFIED = "Please verify your phone number with the code we text you before placing the order."

_REFERENCE = re.compile(r"^[A-Za-z0-9_-]{6,40}$")


class OrderItemIn(BaseModel):
    product_id: int
    #: 0, negatives and absurd amounts are refused (they used to be silently
    #: turned into 1). Stock is the real ceiling, checked below under lock.
    quantity: int = Field(default=1, ge=1, le=100)


class OrderCreate(BaseModel):
    customer_name:  str
    customer_email: EmailStr
    customer_phone: str
    shipping_address: str
    payment_method: str
    # Required for NayaPay: the ID of the transfer the customer just made.
    payment_reference: str | None = None
    # Kept only to refuse it (see COUPONS_CLOSED).
    discount_code:  str | None = Field(default=None, max_length=64)
    # What the shopper was shown. Never used as a price: the server works out
    # the total itself and only checks that the two agree.
    expected_total: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    # From POST /api/verification/phone/verify: proof the customer controls
    # this phone. Required when PHONE_OTP_REQUIRED is on; single-use.
    verification_token: str | None = Field(default=None, max_length=200)
    items:          list[OrderItemIn]

    @model_validator(mode="after")
    def _reference_for_nayapay(self):
        ref = (self.payment_reference or "").strip()
        if self.payment_method == "nayapay":
            if not _REFERENCE.match(ref):
                raise ValueError(
                    "Enter the NayaPay transaction ID (6 to 40 letters or digits) "
                    "from your payment receipt.")
            self.payment_reference = ref
        else:
            self.payment_reference = None
        return self

    @field_validator("customer_name")
    @classmethod
    def _validate_name(cls, v: str) -> str:
        v = v.strip()
        if len(v) < 2:
            raise ValueError("Please enter your full name.")
        return v

    @field_validator("shipping_address")
    @classmethod
    def _validate_address(cls, v: str) -> str:
        v = v.strip()
        if len(v) < 10:
            raise ValueError("Please enter a full delivery address.")
        return v

    @field_validator("customer_phone")
    @classmethod
    def _normalize_phone(cls, v: str) -> str:
        digits = re.sub(r"\D", "", v)
        if len(digits) < 10:
            raise ValueError("Phone number must have at least 10 digits.")
        return digits

    @field_validator("payment_method")
    @classmethod
    def _validate_payment(cls, v: str) -> str:
        v = v.lower().strip()
        if v not in PAYMENT_METHODS:
            raise ValueError(f"payment_method must be one of {sorted(PAYMENT_METHODS)}")
        return v


class OrderItemOut(BaseModel):
    product_id: int
    name:       str
    price:      float
    quantity:   int


class OrderOut(BaseModel):
    id:              int
    customer_name:   str
    customer_email:  str
    customer_phone:  str
    shipping_address: str | None = None
    payment_method:  str
    payment_status:  str = "unpaid"
    payment_reference: str | None = None
    items:           list[dict]
    total_amount:    float
    status:          str
    phone_verified:  bool = False
    # UC-12: the coupon applied (null when none) and the rupees it took off.
    # total_amount is already the payable amount after the discount.
    discount_code:   str | None = None
    discount_amount: float | None = None
    email_sent:      bool = False

    model_config = {"from_attributes": True}


class PaymentInfoOut(BaseModel):
    nayapay: dict | None = None
    # True when Safepay is configured. Nothing else about it is sent:
    # the keys stay on the server.
    safepay: bool = False


@router.get("/payment-info", response_model=PaymentInfoOut,
            summary="Where customers send a NayaPay payment")
def payment_info():
    s = get_settings()
    nayapay = None
    if s.NAYAPAY_NUMBER.strip():
        nayapay = {
            "number": s.NAYAPAY_NUMBER.strip(),
            "account_name": s.NAYAPAY_ACCOUNT_NAME.strip() or None,
        }
    return PaymentInfoOut(nayapay=nayapay, safepay=safepay_enabled())


@router.post("", response_model=OrderOut, summary="Place a new order")
def create_order(payload: OrderCreate, request: Request, db: Session = Depends(get_db)):
    if not payload.items:
        raise HTTPException(status_code=400, detail="Order must contain at least one item.")
    if payload.discount_code is not None and payload.discount_code.strip():
        raise HTTPException(status_code=400, detail=COUPONS_CLOSED)

    if payload.payment_method == "safepay" and not safepay_enabled():
        raise HTTPException(status_code=400, detail="Safepay is not available right now.")

    # Phone verification. With no token and verification not required (the
    # default until an SMS provider exists) this does nothing, and the order is
    # simply recorded as "not verified". A token that is sent is always checked.
    verification = None
    token = (payload.verification_token or "").strip()
    if get_settings().PHONE_OTP_REQUIRED and not token:
        raise HTTPException(status_code=403, detail=PHONE_NOT_VERIFIED)
    if token:
        try:
            verification = phone_verification.consume_token(db, token, payload.customer_phone)
        except phone_verification.VerificationError as err:
            raise HTTPException(status_code=err.status, detail=err.detail) from None

    if payload.payment_method == "nayapay":
        if not get_settings().NAYAPAY_NUMBER.strip():
            raise HTTPException(status_code=400, detail="NayaPay is not available right now.")
        # One transfer pays for one order. Without this, a single receipt
        # could be quoted on every order the customer places.
        reused = (
            db.query(Order.id)
            .filter(Order.payment_method == "nayapay",
                    func.lower(Order.payment_reference) == payload.payment_reference.lower())
            .first()
        )
        if reused:
            raise HTTPException(
                status_code=409,
                detail="That transaction ID has already been used on another order.")

    resolved_items: list[dict] = []
    decrements: list[tuple] = []
    subtotal = Decimal("0.00")
    wanted: dict[int, int] = {}
    for entry in payload.items:
        wanted[entry.product_id] = wanted.get(entry.product_id, 0) + max(1, entry.quantity)

    locked_products = {}
    for product_id in sorted(wanted):
        product = (
            db.query(Product)
            .filter(Product.id == product_id)
            .with_for_update()
            .first()
        )
        if product is None:
            raise HTTPException(status_code=404, detail=f"Product {product_id} not found.")
        locked_products[product_id] = product

    offers = discount_rules.offers_for(db, locked_products.values())

    for product_id, qty in wanted.items():
        product = locked_products[product_id]
        if product.is_hidden:
            raise HTTPException(
                status_code=409,
                detail=f"“{product.name}” is no longer available.",
            )
        on_hand = int(product.stock or 0)
        if on_hand < qty:
            # 409, not 400: the request was well formed, the world changed.
            raise HTTPException(
                status_code=409,
                detail=(f"“{product.name}” is out of stock."
                        if on_hand == 0 else
                        f"Only {on_hand} left of “{product.name}” "
                        f"— you asked for {qty}."),
            )
        decrements.append((product, on_hand - qty))
        offer = offers.get(product.id)
        line = {
            "product_id": product.id,
            "name": product.name,
            # "price" stays what one unit is charged, so receipts, e-mails,
            # tracking and the admin need no change.
            "price": float(offer.sale) if offer else product.price,
            "quantity": qty,
        }
        if offer:
            line["original_price"] = float(offer.original)
        resolved_items.append(line)
        subtotal += discount_rules.money(line["price"]) * qty

    if payload.expected_total is not None and discount_rules.money(payload.expected_total) != subtotal:
        # The stock locks taken above are released when the request ends.
        raise HTTPException(status_code=409, detail=PRICES_CHANGED)
    total = float(subtotal)
    for product, left in decrements:
        product.stock = left

    order = Order(
        customer_name=payload.customer_name,
        customer_email=payload.customer_email,
        customer_phone=payload.customer_phone,
        shipping_address=payload.shipping_address,
        payment_method=payload.payment_method,
        # Online payments start "awaiting": the order holds its stock while
        # the customer pays, and only a verified result marks it paid.
        payment_status="cod" if payload.payment_method == "cod" else "awaiting",
        payment_reference=payload.payment_reference,
        items=resolved_items,
        total_amount=total,
        status="pending",
    )
    if verification is not None:
        order.phone_verified = True
        order.phone_verified_at = verification.verified_at
    db.add(order)
    if verification is not None:
        db.flush()                                  # the order's number, to record which order used the verification
        verification.order_id = order.id
    db.commit()                                     # the order and the used-up verification save together
    db.refresh(order)

    # Order id, method and amount are enough to trace an order; the
    # customer's name and phone stay in the database, not in log files.
    logger.info("Order #%s placed via %s — %d item(s), Rs.%.0f",
                order.id, order.payment_method, len(resolved_items), order.total_amount)

    # After the commit, never before: the order is the record, and a mail
    # server that is down or misconfigured must not be able to undo it.
    email_sent = send_order_confirmation(order)

    result = OrderOut.model_validate(order)
    result.email_sent = email_sent
    return result


TRACK_MAX_FAILURES = 10
TRACK_WINDOW_S = 15 * 60
_track_limiter = RateLimiter(TRACK_MAX_FAILURES, TRACK_WINDOW_S, limiter_store("order_lookup"))
#: The in-process hit times, per client. Kept under its old name for tests.
_track_failures = memory_counts(_track_limiter.store)

#: One answer for every kind of mismatch (no such order, wrong phone), so the
#: reply never tells a stranger which order numbers or phones exist.
TRACK_NOT_FOUND = "No order matches that order number and phone number."


class TrackedItemOut(BaseModel):
    name:     str
    price:    float
    quantity: int


class TrackedOrderOut(BaseModel):
    """What public order tracking returns: the order's progress, nothing more."""
    id:             int
    status:         str
    payment_method: str
    payment_status: str
    items:          list[TrackedItemOut]
    total_amount:   float
    created_at:     datetime | None = None


@router.get("/track", response_model=TrackedOrderOut, summary="Track one order by order number and phone")
def track_order(
    request: Request,
    order_id: int = Query(..., ge=1, le=2_147_483_647),
    phone: str = Query(..., max_length=40),
    db: Session = Depends(get_db),
):
    client = client_key(request)
    now = time.time()
    if _track_limiter.blocked(client, now):
        raise HTTPException(status_code=429, detail="Too many attempts. Please wait a few minutes and try again.")

    digits = re.sub(r"\D", "", phone)
    if len(digits) < 10:
        raise HTTPException(status_code=400, detail="Enter a valid phone number.")

    order = db.query(Order).filter(Order.id == order_id).first()
    # Constant-time compare, and the same answer whether the order is missing
    # or the phone is wrong.
    if order is None or not hmac.compare_digest(str(order.customer_phone), digits):
        _track_limiter.record(client, now)
        raise HTTPException(status_code=404, detail=TRACK_NOT_FOUND)

    # A Safepay payment made but never returned from is settled here too.
    reconcile_safepay(db, [order])
    return TrackedOrderOut(
        id=order.id,
        status=order.status,
        payment_method=order.payment_method,
        payment_status=order.payment_status,
        items=[
            TrackedItemOut(name=str(i.get("name", "")), price=float(i.get("price", 0)),
                           quantity=int(i.get("quantity", 1)))
            for i in (order.items or [])
        ],
        total_amount=order.total_amount,
        created_at=order.created_at,
    )


class ReceiptAccessIn(BaseModel):
    phone: str = Field(..., max_length=40)


@router.post("/{order_id}/receipt", summary="The receipt of one order (order number + phone)")
def get_receipt(order_id: int, payload: ReceiptAccessIn, request: Request, db: Session = Depends(get_db)):
    """Built from the stored order only (see services/receipt.py)."""
    if not 1 <= order_id <= 2_147_483_647:
        raise HTTPException(status_code=404, detail=TRACK_NOT_FOUND)
    order = authorized_order(db, request, order_id, payload.phone)
    reconcile_safepay(db, [order])
    return build_receipt(order)
