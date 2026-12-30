"""SQLAlchemy models — PostgreSQL."""

from datetime import datetime, timezone

from sqlalchemy import (Boolean, CheckConstraint, Column, DateTime, Float, ForeignKey, Index, Integer, LargeBinary,
                        Numeric, SmallInteger, String, Text, text)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB

from app.db.session import Base


class Product(Base):
    __tablename__ = "products"

    id            = Column(Integer, primary_key=True, autoincrement=True)
    name          = Column(String(200), nullable=False)
    category      = Column(String(100), nullable=False, index=True)     # e.g. "Living Room"
    subcategory   = Column(String(100), nullable=False, index=True)     # e.g. "sofas"
    price         = Column(Float, nullable=False)
    tags          = Column(ARRAY(String), nullable=False, default=list)
    image_url     = Column(Text, nullable=False)
    # Typical footprint in centimetres (one size per subcategory at seed time)
    width_cm      = Column(Float, nullable=True)    # left–right on the floor
    depth_cm      = Column(Float, nullable=True)    # front–back on the floor
    height_cm     = Column(Float, nullable=True)    # floor to top
    # Where those sizes came from: verified | model_measured | estimated |
    # manual (app/data/dimensions.py). Null when the product has no sizes.
    dims_source   = Column(String(20), nullable=True)
    # GLB for 3D room placement; null when the subcategory has no model yet
    model_url     = Column(Text, nullable=True)
    color         = Column(String(30), nullable=True, index=True)
    color_hex     = Column(String(7), nullable=True)
    material      = Column(String(40), nullable=True)
    style         = Column(String(40), nullable=True)
    source        = Column(String(60), nullable=True)
    license       = Column(String(30), nullable=True)
    stock         = Column(Integer, nullable=False, default=0, server_default="0")
    is_hidden     = Column(Boolean, nullable=False, default=False, server_default="false")
    created_at    = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class Event(Base):
    """One recorded interaction, for the admin dashboard's charts."""

    __tablename__ = "events"

    id         = Column(Integer, primary_key=True, autoincrement=True)
    # "view" (product page), "click" (product card), "search", "visit"
    kind       = Column(String(20), nullable=False, index=True)
    product_id = Column(Integer, nullable=True, index=True)
    # The search text, for kind="search"
    query      = Column(String(120), nullable=True)
    # Where the visitor came from, for kind="visit" — a bare host, never a
    # full URL, so no query strings or paths from other sites are stored.
    referrer   = Column(String(120), nullable=True, index=True)
    path       = Column(String(200), nullable=True)
    created_at = Column(DateTime(timezone=True), index=True,
                        default=lambda: datetime.now(timezone.utc))


class Review(Base):
    """A shopper's star rating and comment on a product."""

    __tablename__ = "reviews"

    id         = Column(Integer, primary_key=True, autoincrement=True)
    product_id = Column(Integer, nullable=False, index=True)
    author     = Column(String(60), nullable=False)
    rating     = Column(SmallInteger, nullable=False)
    comment    = Column(Text, nullable=False, default="")
    client     = Column(String(64), nullable=True, index=True)
    is_hidden  = Column(Boolean, nullable=False, default=False, server_default="false")
    created_at = Column(DateTime(timezone=True), index=True,
                        default=lambda: datetime.now(timezone.utc))


class Feedback(Base):
    """A shopper's verdict on one recommendation, and the room it was made for."""

    __tablename__ = "feedback"

    id             = Column(Integer, primary_key=True, autoincrement=True)
    upload_id      = Column(String(40), nullable=False, index=True)
    product_id     = Column(Integer, nullable=False, index=True)
    # +1 good, -1 bad
    vote           = Column(SmallInteger, nullable=False)
    # float32 CLIP vector of the room photo, or NULL when the scan is no
    # longer in memory (then the vote still counts, but only globally).
    room_embedding = Column(LargeBinary, nullable=True)
    created_at     = Column(DateTime(timezone=True), index=True,
                            default=lambda: datetime.now(timezone.utc))


class RoomLayout(Base):
    """A shopper's furniture arrangement in the 3D view of one scanned room."""

    __tablename__ = "room_layouts"

    id         = Column(Integer, primary_key=True, autoincrement=True)
    upload_id  = Column(String(40), nullable=False, unique=True, index=True)
    layout     = Column(JSONB, nullable=False)
    updated_at = Column(DateTime(timezone=True), index=True,
                        default=lambda: datetime.now(timezone.utc),
                        onupdate=lambda: datetime.now(timezone.utc))


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        Index("uq_orders_safepay_reference", "payment_reference", unique=True,
              postgresql_where=text("payment_method = 'safepay' AND payment_reference IS NOT NULL")),
    )

    id              = Column(Integer, primary_key=True, autoincrement=True)
    customer_name   = Column(String(200), nullable=False)
    customer_email  = Column(String(200), nullable=False)
    customer_phone  = Column(String(50), nullable=False)
    payment_method  = Column(String(50), nullable=False)   # "cod" or "safepay" (older rows: "nayapay", "jazzcash")
    payment_status  = Column(String(20), nullable=False, default="unpaid", server_default="unpaid")
    # The transaction ID the customer quoted, so the admin can find the
    # transfer in the NayaPay app.
    payment_reference = Column(String(60), nullable=True, index=True)
    # Where the order goes. Nullable because rows placed before this column
    # existed have no address to backfill with; new orders always carry one.
    shipping_address = Column(Text, nullable=True)
    items           = Column(JSONB, nullable=False)        # [{product_id, name, price, qty}, ...]
    total_amount    = Column(Float, nullable=False)
    status          = Column(String(30), nullable=False, default="pending")
    created_at      = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    discount_code   = Column(String(32), nullable=True)
    discount_amount = Column(Numeric(12, 2), nullable=True)
    # Whether the customer proved they control this phone (a text message code)
    # when ordering. Orders from before verification existed are false, i.e.
    # "not verified", which is accurate: nobody checked them.
    phone_verified    = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    phone_verified_at = Column(DateTime(timezone=True), nullable=True)


class Coupon(Base):
    """A discount code (UC-12)."""
    __tablename__ = "coupons"
    __table_args__ = (
        CheckConstraint("code ~ '^[A-Z0-9-]{3,32}$'", name="ck_coupons_code_format"),
        CheckConstraint("discount_type IN ('percent', 'fixed')", name="ck_coupons_type"),
        CheckConstraint("value > 0", name="ck_coupons_value_positive"),
        CheckConstraint("discount_type <> 'percent' OR value <= 100", name="ck_coupons_percent_max"),
    )

    id            = Column(Integer, primary_key=True, autoincrement=True)
    code          = Column(String(32), nullable=False, unique=True)
    discount_type = Column(String(10), nullable=False)
    value         = Column(Numeric(12, 2), nullable=False)
    is_active     = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    created_at    = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class ProductDiscount(Base):
    """A discount the admin put on one product (at most one record per product)."""

    __tablename__ = "product_discounts"
    __table_args__ = (
        CheckConstraint("discount_type IN ('percent', 'fixed')", name="ck_discounts_type"),
        CheckConstraint("value > 0", name="ck_discounts_value_positive"),
        CheckConstraint("discount_type <> 'percent' OR value <= 100", name="ck_discounts_percent_max"),
        CheckConstraint("starts_at IS NULL OR ends_at IS NULL OR ends_at > starts_at", name="ck_discounts_dates"),
    )

    id            = Column(Integer, primary_key=True, autoincrement=True)
    product_id    = Column(Integer, ForeignKey("products.id", ondelete="CASCADE"), nullable=False, unique=True)
    discount_type = Column(String(10), nullable=False)          # "percent" or "fixed" (rupees)
    value         = Column(Numeric(12, 2), nullable=False)
    is_active     = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    starts_at     = Column(DateTime(timezone=True), nullable=True)   # null = from now
    ends_at       = Column(DateTime(timezone=True), nullable=True)   # null = no expiry; this instant is expired
    created_at    = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at    = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc),
                           onupdate=lambda: datetime.now(timezone.utc))


class PhoneVerification(Base):
    """One text-message code sent to one phone number (app/services/phone_verification.py).

    The code itself is never stored: only a salted hash. After the right code,
    ``token_hash`` holds the hash of a single-use token the browser sends with
    the order; ``consumed_at`` and ``order_id`` record the order it was used for.
    """

    __tablename__ = "phone_verifications"

    id               = Column(Integer, primary_key=True, autoincrement=True)
    phone            = Column(String(20), nullable=False, index=True)    # digits only, as the order stores it
    salt             = Column(String(32), nullable=False)
    code_hash        = Column(String(64), nullable=False)
    created_at       = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    expires_at       = Column(DateTime(timezone=True), nullable=False)
    attempts         = Column(Integer, nullable=False, default=0, server_default=text("0"))
    verified_at      = Column(DateTime(timezone=True), nullable=True)
    token_hash       = Column(String(64), nullable=True, unique=True)
    token_expires_at = Column(DateTime(timezone=True), nullable=True)
    consumed_at      = Column(DateTime(timezone=True), nullable=True)
    order_id         = Column(Integer, nullable=True)


class RateLimit(Base):
    """Recent attempts per client for one rate limit (app/security/rate_limit.py, PostgresStore).

    One row per (scope, key): ``scope`` names the limit ("admin_login"), ``key``
    is who it is counted against (a client address). ``hits`` holds the times of
    the attempts still inside the limit's window, oldest first, so the newest
    is the last element. Rows are created and trimmed by that store's atomic
    statements; nothing else writes here.
    """

    __tablename__ = "rate_limits"

    scope = Column(String(40), primary_key=True)
    key   = Column(String(200), primary_key=True)
    hits  = Column(ARRAY(DateTime(timezone=True)), nullable=False, server_default=text("'{}'"))


class Customer(Base):
    """An optional customer account. Guest checkout does not need one."""

    __tablename__ = "customers"
    __table_args__ = (CheckConstraint("email = lower(email)", name="ck_customers_email_lower"),)

    id            = Column(Integer, primary_key=True, autoincrement=True)
    email         = Column(String(254), nullable=False, unique=True)    # stored lower-case; not verified
    name          = Column(String(100), nullable=False)
    password_hash = Column(String(200), nullable=False)                 # scrypt, see app/security/passwords.py
    created_at    = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    last_login_at = Column(DateTime(timezone=True), nullable=True)


class CustomerSession(Base):
    """One signed-in browser. Only a hash of its token is kept; deleting the row signs it out."""

    __tablename__ = "customer_sessions"

    id          = Column(Integer, primary_key=True, autoincrement=True)
    customer_id = Column(Integer, ForeignKey("customers.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash  = Column(String(64), nullable=False, unique=True)
    created_at  = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    expires_at  = Column(DateTime(timezone=True), nullable=False)


class CustomerFavorite(Base):
    """A product a customer saved. One row per (customer, product)."""

    __tablename__ = "customer_favorites"

    customer_id = Column(Integer, ForeignKey("customers.id", ondelete="CASCADE"), primary_key=True)
    product_id  = Column(Integer, ForeignKey("products.id", ondelete="CASCADE"), primary_key=True)
    created_at  = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class CustomerDesign(Base):
    """A room design saved to a customer's account: a copy of the editor's layout for one scan.

    ``layout`` is stored exactly as the room editor produced it (room size,
    zones, furniture with positions and rotation angles, colour, ...), so a
    design opens the same way a guest's saved layout does.
    """

    __tablename__ = "customer_designs"

    id          = Column(Integer, primary_key=True, autoincrement=True)
    customer_id = Column(Integer, ForeignKey("customers.id", ondelete="CASCADE"), nullable=False)
    name        = Column(String(100), nullable=False)
    upload_id   = Column(String(40), nullable=False)       # the scan this design is for
    layout      = Column(JSONB, nullable=False)
    created_at  = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at  = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc),
                         onupdate=lambda: datetime.now(timezone.utc))

    __table_args__ = (Index("ix_customer_designs_owner", "customer_id", "updated_at"),)
