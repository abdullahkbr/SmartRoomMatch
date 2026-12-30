"""Admin routes — order dashboard."""

import logging
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import get_settings
from app.data.dimensions import DIMS_MANUAL, MAX_DIMENSION_CM, MIN_DIMENSION_CM, is_plausible_cm
from app.db.models import Event, Order, Product, Review
from app.db.session import get_db
from app.security.admin_auth import (
    admin_enabled,
    clear_login_failures,
    issue_token,
    login_blocked,
    record_login_failure,
    require_admin,
    verify_password,
)
from app.security.rate_limit import client_key
from app.api.payments import (
    REFUND_REQUIRED,
    lock_order,
    reconcile as reconcile_safepay,
    settle_before_cancel,
)
from app.services import order_review, safepay
from app.services.mailer import send_payment_update, send_status_update

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/admin", tags=["admin"])

#: Where uploaded product images are reachable from. The frontend runs on a
#: different port, so a relative path would resolve against the wrong origin.
_PUBLIC_BASE = "http://127.0.0.1:8000"

TRANSITIONS: dict[str, set[str]] = {
    "pending":   {"confirmed", "cancelled"},
    "confirmed": {"shipped", "cancelled"},
    "shipped":   {"delivered"},
    "delivered": set(),
    "cancelled": set(),
}

#: Statuses whose change is worth telling the customer about.
NOTIFY_ON = {"confirmed", "shipped", "delivered", "cancelled"}


class LoginIn(BaseModel):
    password: str


class LoginOut(BaseModel):
    token: str
    expires_at: int


class OrderRow(BaseModel):
    id: int
    customer_name: str
    customer_email: str
    customer_phone: str
    shipping_address: str | None = None
    payment_method: str
    payment_status: str = "unpaid"
    payment_reference: str | None = None
    items: list[dict]
    total_amount: float
    #: UC-12: coupon applied and rupees it took off (null when none).
    discount_code: str | None = None
    discount_amount: float | None = None
    status: str
    created_at: datetime | None = None
    #: Whether the customer received a text code at this phone when ordering.
    #: False for every order placed before verification existed: nobody checked.
    phone_verified: bool = False
    phone_verified_at: datetime | None = None
    #: "phone_verified" or "phone_not_verified", spelled out for the UI.
    verification_status: str = "phone_not_verified"
    #: What this order may become next, so the UI does not have to know.
    next_statuses: list[str] = []
    #: What the payment may become next ("paid" / "rejected"), NayaPay only.
    next_payments: list[str] = []

    model_config = {"from_attributes": True}


class StatusIn(BaseModel):
    status: str


class StatsOut(BaseModel):
    total_orders: int
    pending: int
    revenue: float
    by_status: dict[str, int]


#: Where a NayaPay payment can go from where it is. Only while the order is
#: still pending: once it is confirmed the payment was, by definition, checked.
PAYMENT_TRANSITIONS: dict[str, set[str]] = {
    "awaiting": {"paid", "rejected"},
    "rejected": {"paid"},
    "paid":     set(),
}


def _payment_gate_open(order: Order) -> bool:
    """An order paid online may only be confirmed once its payment is in: matched by the admin."""
    return order.payment_method not in ("nayapay", "jazzcash", "safepay") or order.payment_status == "paid"


def _row(order: Order) -> OrderRow:
    row = OrderRow.model_validate(order)
    row.verification_status = order_review.verification_status(order)
    nxt = set(TRANSITIONS.get(order.status, set()))
    if not _payment_gate_open(order):
        nxt.discard("confirmed")
    row.next_statuses = sorted(nxt)
    if order.payment_method == "nayapay" and order.status == "pending":
        row.next_payments = sorted(PAYMENT_TRANSITIONS.get(order.payment_status, set()))
    return row


@router.post("/login", response_model=LoginOut, summary="Exchange the admin password for a token")
def login(payload: LoginIn, request: Request):
    if not admin_enabled():
        raise HTTPException(
            status_code=503,
            detail="Admin access is not configured. Set ADMIN_PASSWORD in the backend .env.",
        )
    client = client_key(request)
    if login_blocked(client):
        logger.warning("Admin login refused: too many failed attempts.")
        raise HTTPException(status_code=429,
                            detail="Too many failed attempts. Try again in 15 minutes.")
    if not verify_password(payload.password):
        # No detail about which part was wrong: there is one credential, and
        # saying more only helps someone guessing.
        record_login_failure(client)
        logger.warning("Admin login failed.")
        raise HTTPException(status_code=401, detail="Incorrect password.")
    clear_login_failures(client)
    token, expires = issue_token()
    logger.info("Admin signed in.")
    return LoginOut(token=token, expires_at=expires)


@router.get("/stats", response_model=StatsOut, dependencies=[Depends(require_admin)],
            summary="Headline counts")
def stats(db: Session = Depends(get_db)):
    by_status = dict(db.query(Order.status, func.count(Order.id)).group_by(Order.status).all())
    # Cancelled and expired orders are not money taken, so they stay out of revenue.
    revenue = (
        db.query(func.coalesce(func.sum(Order.total_amount), 0.0))
        .filter(Order.status.notin_(("cancelled", "expired")))
        .scalar()
    )
    return StatsOut(
        total_orders=sum(by_status.values()),
        pending=by_status.get("pending", 0),
        revenue=float(revenue or 0.0),
        by_status=by_status,
    )


@router.get("/orders", response_model=list[OrderRow], dependencies=[Depends(require_admin)],
            summary="List orders, newest first")
def list_orders(
    status: str | None = Query(default=None, description="Filter by status"),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    query = db.query(Order)
    if status:
        query = query.filter(Order.status == status)
    orders = query.order_by(Order.created_at.desc().nullslast(), Order.id.desc()).limit(limit).all()
    # Safepay payments whose customer never came back to the return URL are
    # settled here by asking Safepay (signed, server-side), not left waiting.
    reconcile_safepay(db, orders)
    return [_row(o) for o in orders]


class ReviewRow(BaseModel):
    order_id: int
    verification_status: str
    #: Something beyond "phone not verified" is worth a look. Not a verdict.
    needs_review: bool
    signals: list[dict[str, str]]


class ReviewOut(BaseModel):
    note: str = order_review.NOTE
    orders: list[ReviewRow]


@router.get("/review-signals", response_model=ReviewOut, dependencies=[Depends(require_admin)],
            summary="Which recent orders deserve a manual check, and why")
def review_signals(
    only_needing_review: bool = Query(default=False, description="Leave out orders with no signal beyond an unverified phone"),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    """Read-only: nothing here changes an order. One query; the patterns are worked out in memory."""
    since = datetime.now(timezone.utc) - timedelta(days=30)
    recent = (db.query(Order).filter(Order.created_at >= since)
              .order_by(Order.created_at.desc().nullslast(), Order.id.desc()).limit(500).all())
    signals = order_review.review_signals(recent)
    rows = [ReviewRow(order_id=o.id, verification_status=order_review.verification_status(o),
                      needs_review=order_review.needs_review(signals[o.id]), signals=signals[o.id])
            for o in recent]
    if only_needing_review:
        rows = [r for r in rows if r.needs_review]
    return ReviewOut(orders=rows[:limit])


@router.get("/orders/{order_id}", response_model=OrderRow, dependencies=[Depends(require_admin)],
            summary="One order")
def get_order(order_id: int, db: Session = Depends(get_db)):
    order = db.query(Order).filter(Order.id == order_id).first()
    if order is None:
        raise HTTPException(status_code=404, detail=f"Order #{order_id} not found.")
    return _row(order)


@router.patch("/orders/{order_id}", response_model=OrderRow, dependencies=[Depends(require_admin)],
              summary="Move an order to a new status")
def update_status(order_id: int, payload: StatusIn, db: Session = Depends(get_db)):
    order = db.query(Order).filter(Order.id == order_id).first()
    if order is None:
        raise HTTPException(status_code=404, detail=f"Order #{order_id} not found.")

    wanted = payload.status.strip().lower()

    if wanted == "cancelled" and order.payment_method == "safepay":
        settle_before_cancel(db, order)
        order = lock_order(db, order_id)
        if order is None:
            db.commit()
            raise HTTPException(status_code=404, detail=f"Order #{order_id} not found.")

    if wanted == "confirmed" and not _payment_gate_open(order):
        raise HTTPException(
            status_code=400,
            detail=("This order is paid online and the payment gateway has not "
                    "confirmed the payment yet."
                    if order.payment_method in ("safepay", "jazzcash") else
                    "This order is paid by NayaPay and the payment has not been "
                    "marked received yet. Check the transfer, mark the payment "
                    "received, then confirm."))
    allowed = TRANSITIONS.get(order.status, set())
    if wanted not in allowed:
        raise HTTPException(
            status_code=400,
            detail=(f"An order that is '{order.status}' cannot become '{wanted}'. "
                    f"Allowed: {sorted(allowed) or 'none — this order is final'}."),
        )

    # Cancelling releases the units the order was holding. Only from a
    # non-cancelled state, so cancelling twice cannot credit stock twice.
    if wanted == "cancelled":
        restored = []
        # Products are locked in id order (as when an order is placed), so two
        # cancellations or expiries that share products cannot deadlock.
        for line in sorted((order.items or []), key=lambda l: l.get("product_id") or 0):
            product = (
                db.query(Product)
                .filter(Product.id == line.get("product_id"))
                .with_for_update()
                .first()
            )
            if product is not None:
                product.stock = int(product.stock or 0) + int(line.get("quantity", 1))
                restored.append(f"{product.name} +{line.get('quantity', 1)}")
        if restored:
            logger.info("Order #%s cancelled — stock restored: %s", order.id, ", ".join(restored))

    order.status = wanted
    if wanted == "cancelled" and order.payment_method == "safepay" and order.payment_status == "paid":
        # Safepay holds this customer's money for an order that is now
        # cancelled. Say so plainly for the admin. No refund is made here.
        order.payment_status = REFUND_REQUIRED
        logger.error("Order #%s was cancelled after Safepay payment: flagged %s; refund it in Safepay by hand.",
                     order.id, REFUND_REQUIRED)
    db.commit()
    db.refresh(order)
    logger.info("Order #%s -> %s", order.id, wanted)

    # After the commit, and never allowed to undo it — same rule as placing
    # an order. The status change is the fact; the email is a courtesy.
    if wanted in NOTIFY_ON:
        send_status_update(order)
    return _row(order)


class PaymentIn(BaseModel):
    payment_status: str


@router.patch("/orders/{order_id}/payment", response_model=OrderRow,
              dependencies=[Depends(require_admin)],
              summary="Mark a NayaPay payment received or rejected")
def update_payment(order_id: int, payload: PaymentIn, db: Session = Depends(get_db)):
    order = db.query(Order).filter(Order.id == order_id).first()
    if order is None:
        raise HTTPException(status_code=404, detail=f"Order #{order_id} not found.")
    if order.payment_method != "nayapay":
        raise HTTPException(status_code=400, detail="Only NayaPay orders have a payment to check.")
    if order.status != "pending":
        raise HTTPException(status_code=400,
                            detail=f"The order is already '{order.status}'; its payment can no longer change.")

    wanted = payload.payment_status.strip().lower()
    allowed = PAYMENT_TRANSITIONS.get(order.payment_status, set())
    if wanted not in allowed:
        raise HTTPException(
            status_code=400,
            detail=(f"A payment that is '{order.payment_status}' cannot become '{wanted}'. "
                    f"Allowed: {sorted(allowed) or 'none'}."))

    order.payment_status = wanted
    db.commit()
    db.refresh(order)
    logger.info("Order #%s payment -> %s (ref %s)", order.id, wanted, safepay.mask_ref(order.payment_reference))
    send_payment_update(order)
    return _row(order)


class ProductRow(BaseModel):
    id: int
    name: str
    category: str
    subcategory: str
    price: float
    image_url: str
    model_url: str | None = None
    width_cm: float | None = None
    depth_cm: float | None = None
    height_cm: float | None = None
    dims_source: str | None = None
    color: str | None = None
    color_hex: str | None = None
    stock: int | None = None
    is_hidden: bool = False

    model_config = {"from_attributes": True}


class ProductPatch(BaseModel):
    """Every field optional: this is a patch, and the dashboard sends one
    thing at a time — a stock nudge, a visibility toggle, a price fix."""

    name: str | None = None
    category: str | None = None
    subcategory: str | None = None
    price: float | None = None
    # An admin's sizes replace the seeded ones and are recorded as "manual".
    width_cm: float | None = Field(default=None, ge=MIN_DIMENSION_CM, le=MAX_DIMENSION_CM)
    depth_cm: float | None = Field(default=None, ge=MIN_DIMENSION_CM, le=MAX_DIMENSION_CM)
    height_cm: float | None = Field(default=None, ge=MIN_DIMENSION_CM, le=MAX_DIMENSION_CM)
    color: str | None = None
    color_hex: str | None = None
    stock: int | None = None
    is_hidden: bool | None = None
    #: Relative change, so two admins nudging stock cannot overwrite each
    #: other the way two absolute writes would.
    stock_delta: int | None = None


@router.get("/products", response_model=list[ProductRow],
            dependencies=[Depends(require_admin)],
            summary="List every product, hidden ones included")
def list_products_admin(
    q: str | None = Query(default=None),
    include_hidden: bool = Query(default=True),
    db: Session = Depends(get_db),
):
    query = db.query(Product)
    if not include_hidden:
        query = query.filter(Product.is_hidden.is_(False))
    if q:
        like = f"%{q.strip().lower()}%"
        query = query.filter(func.lower(Product.name).like(like))
    return query.order_by(Product.id.desc()).all()


@router.post("/products", response_model=ProductRow, status_code=201,
             dependencies=[Depends(require_admin)],
             summary="Add a product")
async def create_product(
    name: str = Form(...),
    category: str = Form(...),
    subcategory: str = Form(...),
    price: float = Form(...),
    stock: int = Form(default=0),
    width_cm: float | None = Form(default=None),
    depth_cm: float | None = Form(default=None),
    height_cm: float | None = Form(default=None),
    color: str | None = Form(default=None),
    color_hex: str | None = Form(default=None),
    image: UploadFile | None = File(default=None),
    image_url: str | None = Form(default=None),
    db: Session = Depends(get_db),
):
    """Create a product from the dashboard form."""
    name = name.strip()
    if len(name) < 2:
        raise HTTPException(status_code=400, detail="Give the product a name.")
    if price <= 0:
        raise HTTPException(status_code=400, detail="Price must be more than zero.")
    sizes = (width_cm, depth_cm, height_cm)
    if any(v is not None and not is_plausible_cm(v) for v in sizes):
        raise HTTPException(
            status_code=400,
            detail=f"Sizes must be between {MIN_DIMENSION_CM:g} and {MAX_DIMENSION_CM:g} cm.")

    stored_url = (image_url or "").strip()
    if image is not None and image.filename:
        stored_url = await _save_product_image(image)
    if not stored_url:
        raise HTTPException(status_code=400, detail="Add a product image.")

    product = Product(
        name=name,
        category=category.strip(),
        subcategory=subcategory.strip().lower().replace(" ", "_"),
        price=float(price),
        tags=[subcategory.strip().lower().replace(" ", "_"), "admin"],
        image_url=stored_url,
        width_cm=width_cm, depth_cm=depth_cm, height_cm=height_cm,
        dims_source=DIMS_MANUAL if all(v is not None for v in sizes) else None,
        color=(color or None), color_hex=(color_hex or None),
        stock=max(0, int(stock)),
        is_hidden=False,
    )
    db.add(product)
    db.commit()
    db.refresh(product)
    logger.info("Product #%s added: %s", product.id, product.name)
    return product


@router.patch("/products/{product_id}", response_model=ProductRow,
              dependencies=[Depends(require_admin)],
              summary="Update stock, visibility or details")
def update_product(product_id: int, payload: ProductPatch, db: Session = Depends(get_db)):
    product = db.query(Product).filter(Product.id == product_id).first()
    if product is None:
        raise HTTPException(status_code=404, detail=f"Product {product_id} not found.")

    data = payload.model_dump(exclude_unset=True)
    delta = data.pop("stock_delta", None)
    if delta is not None:
        # Floored at zero: negative stock is not a state worth representing.
        product.stock = max(0, (product.stock or 0) + int(delta))
    for field, value in data.items():
        if value is not None:
            setattr(product, field, value)
    if any(data.get(f) is not None for f in ("width_cm", "depth_cm", "height_cm")):
        product.dims_source = DIMS_MANUAL
    if product.stock is not None:
        product.stock = max(0, int(product.stock))

    db.commit()
    db.refresh(product)
    logger.info("Product #%s updated: %s", product.id, sorted(data) + (["stock_delta"] if delta else []))
    return product


@router.delete("/products/{product_id}", status_code=204,
               dependencies=[Depends(require_admin)],
               summary="Remove a product permanently")
def delete_product(product_id: int, db: Session = Depends(get_db)):
    product = db.query(Product).filter(Product.id == product_id).first()
    if product is None:
        raise HTTPException(status_code=404, detail=f"Product {product_id} not found.")
    db.delete(product)
    db.commit()
    logger.info("Product #%s deleted.", product_id)
    return None


async def _save_product_image(image: UploadFile) -> str:
    """Store an uploaded image and return the URL the frontend should use."""
    suffix = Path(image.filename or "").suffix.lower()
    if suffix not in {".jpg", ".jpeg", ".png", ".webp"}:
        raise HTTPException(status_code=400, detail="Image must be JPG, PNG or WEBP.")
    raw = await image.read()
    if len(raw) > 6 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Image must be under 6 MB.")

    target_dir = Path(__file__).resolve().parents[2] / "storage" / "products"
    target_dir.mkdir(parents=True, exist_ok=True)
    filename = f"{uuid.uuid4().hex}{suffix}"
    (target_dir / filename).write_bytes(raw)
    # Absolute, because this is served by the backend rather than sitting in
    # the frontend's asset tree like the generated thumbnails do.
    return f"{_PUBLIC_BASE}/product-images/{filename}"


class CountRow(BaseModel):
    label: str
    value: int
    #: Set for product rows, so the dashboard can link through.
    product_id: int | None = None


class AnalyticsOut(BaseModel):
    days: int
    trending: list[CountRow]      # products bought, weighted by recency
    most_clicked: list[CountRow]
    most_searched: list[CountRow]
    sources: list[CountRow]
    daily_visits: list[CountRow]
    totals: dict[str, int]


@router.get("/analytics", response_model=AnalyticsOut,
            dependencies=[Depends(require_admin)],
            summary="Counts behind the dashboard charts")
def analytics(
    days: int = Query(default=30, ge=1, le=365),
    limit: int = Query(default=8, ge=1, le=25),
    db: Session = Depends(get_db),
):
    since = datetime.now(timezone.utc) - timedelta(days=days)

    def event_counts(kind: str):
        return (
            db.query(Event.product_id, func.count(Event.id).label("n"))
            .filter(Event.kind == kind, Event.created_at >= since,
                    Event.product_id.isnot(None))
            .group_by(Event.product_id).order_by(func.count(Event.id).desc())
            .limit(limit).all()
        )

    # Product names are resolved in one pass rather than per row, so a chart
    # of eight items is two queries and not nine.
    def name_rows(rows):
        ids = [r[0] for r in rows]
        names = dict(
            db.query(Product.id, Product.name).filter(Product.id.in_(ids)).all()
        ) if ids else {}
        return [CountRow(label=names.get(pid, f"Product {pid}"), value=n, product_id=pid)
                for pid, n in rows]

    most_clicked = name_rows(event_counts("click"))

    searched = (
        db.query(Event.query, func.count(Event.id))
        .filter(Event.kind == "search", Event.created_at >= since, Event.query.isnot(None))
        .group_by(Event.query).order_by(func.count(Event.id).desc()).limit(limit).all()
    )

    sources = (
        db.query(Event.referrer, func.count(Event.id))
        .filter(Event.kind == "visit", Event.created_at >= since)
        .group_by(Event.referrer).order_by(func.count(Event.id).desc()).limit(limit).all()
    )

    daily = (
        db.query(func.date(Event.created_at), func.count(Event.id))
        .filter(Event.kind == "visit", Event.created_at >= since)
        .group_by(func.date(Event.created_at))
        .order_by(func.date(Event.created_at)).all()
    )

    sold: dict[int, int] = {}
    for (items,) in db.query(Order.items).filter(Order.created_at >= since,
                                                 Order.status.notin_(("cancelled", "expired"))).all():
        for line in (items or []):
            pid = line.get("product_id")
            if pid is not None:
                sold[pid] = sold.get(pid, 0) + int(line.get("quantity", 1))
    top_sold = sorted(sold.items(), key=lambda kv: -kv[1])[:limit]

    totals = {
        "visits": db.query(func.count(Event.id))
                    .filter(Event.kind == "visit", Event.created_at >= since).scalar() or 0,
        "clicks": db.query(func.count(Event.id))
                    .filter(Event.kind == "click", Event.created_at >= since).scalar() or 0,
        "searches": db.query(func.count(Event.id))
                      .filter(Event.kind == "search", Event.created_at >= since).scalar() or 0,
        "units_sold": sum(sold.values()),
    }

    return AnalyticsOut(
        days=days,
        trending=name_rows(top_sold),
        most_clicked=most_clicked,
        most_searched=[CountRow(label=q, value=n) for q, n in searched],
        sources=[CountRow(label=(r or "Direct"), value=n) for r, n in sources],
        daily_visits=[CountRow(label=str(d), value=n) for d, n in daily],
        totals=totals,
    )


# ── Review moderation ──────────────────────────────────────────────────────

class ReviewAdminRow(BaseModel):
    id: int
    product_id: int
    product_name: str
    author: str
    rating: int
    comment: str
    is_hidden: bool
    created_at: datetime


class ReviewPatch(BaseModel):
    is_hidden: bool


def _review_row(review: Review, name: str | None) -> ReviewAdminRow:
    return ReviewAdminRow(
        id=review.id, product_id=review.product_id,
        product_name=name or f"Product #{review.product_id}",
        author=review.author, rating=int(review.rating), comment=review.comment or "",
        is_hidden=bool(review.is_hidden), created_at=review.created_at,
    )


@router.get("/reviews", response_model=list[ReviewAdminRow],
            dependencies=[Depends(require_admin)],
            summary="Every review, hidden ones included, newest first")
def list_reviews_admin(hidden: bool | None = Query(default=None),
                       db: Session = Depends(get_db)):
    q = db.query(Review, Product.name).outerjoin(Product, Product.id == Review.product_id)
    if hidden is not None:
        q = q.filter(Review.is_hidden.is_(hidden))
    rows = q.order_by(Review.created_at.desc(), Review.id.desc()).limit(300).all()
    return [_review_row(r, name) for r, name in rows]


@router.patch("/reviews/{review_id}", response_model=ReviewAdminRow,
              dependencies=[Depends(require_admin)],
              summary="Hide or show a review")
def patch_review(review_id: int, payload: ReviewPatch, db: Session = Depends(get_db)):
    review = db.query(Review).filter(Review.id == review_id).first()
    if review is None:
        raise HTTPException(status_code=404, detail="Review not found.")
    review.is_hidden = payload.is_hidden
    db.commit()
    db.refresh(review)
    name = db.query(Product.name).filter(Product.id == review.product_id).scalar()
    return _review_row(review, name)


@router.delete("/reviews/{review_id}", status_code=204,
               dependencies=[Depends(require_admin)],
               summary="Delete a review for good")
def delete_review(review_id: int, db: Session = Depends(get_db)):
    review = db.query(Review).filter(Review.id == review_id).first()
    if review is None:
        raise HTTPException(status_code=404, detail="Review not found.")
    db.delete(review)
    db.commit()
