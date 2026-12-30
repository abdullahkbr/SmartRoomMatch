"""Product reviews."""

import logging
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.db.models import Product, Review
from app.db.session import get_db
from app.security.rate_limit import RateLimiter, client_key, limiter_store, memory_counts

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/products", tags=["reviews"])

MAX_PER_HOUR = 3
_WINDOW_S = 3600
# Counts every attempt, and a review made exactly an hour ago still counts.
_limiter = RateLimiter(MAX_PER_HOUR, _WINDOW_S, limiter_store("review_post"), inclusive_window=True)
#: The in-process hit times, per client. Kept under its old name.
_recent = memory_counts(_limiter.store)

#: How many reviews one page of the list returns.
PAGE = 50


def _client(request: Request) -> str:
    return client_key(request)


def _rate_limited(client: str) -> bool:
    """True when this client has used its reviews for the hour; otherwise counts this one."""
    return not _limiter.allow(client)


class ReviewIn(BaseModel):
    author: str = Field(min_length=2, max_length=60)
    rating: int = Field(ge=1, le=5)
    comment: str = Field(default="", max_length=1000)

    @field_validator("author", "comment")
    @classmethod
    def _tidy(cls, v: str) -> str:
        return " ".join(v.split())


class ReviewOut(BaseModel):
    id: int
    author: str
    rating: int
    comment: str
    created_at: datetime

    model_config = {"from_attributes": True}


class SummaryOut(BaseModel):
    count: int
    average: float
    #: Reviews per star, keyed "1".."5".
    distribution: dict[str, int]


class ReviewsOut(BaseModel):
    summary: SummaryOut
    reviews: list[ReviewOut]


def summarise(db: Session, product_id: int) -> SummaryOut:
    rows = (
        db.query(Review.rating, func.count(Review.id))
        .filter(Review.product_id == product_id, Review.is_hidden.is_(False))
        .group_by(Review.rating)
        .all()
    )
    dist = {str(n): 0 for n in range(1, 6)}
    for rating, n in rows:
        dist[str(int(rating))] = int(n)
    count = sum(dist.values())
    total = sum(int(k) * v for k, v in dist.items())
    return SummaryOut(count=count, average=round(total / count, 2) if count else 0.0,
                      distribution=dist)


def _product_or_404(db: Session, product_id: int) -> None:
    if db.query(Product.id).filter(Product.id == product_id).first() is None:
        raise HTTPException(status_code=404, detail="Unknown product.")


@router.get("/{product_id}/reviews", response_model=ReviewsOut)
def list_reviews(product_id: int, db: Session = Depends(get_db)) -> ReviewsOut:
    _product_or_404(db, product_id)
    rows = (
        db.query(Review)
        .filter(Review.product_id == product_id, Review.is_hidden.is_(False))
        .order_by(Review.created_at.desc(), Review.id.desc())
        .limit(PAGE)
        .all()
    )
    return ReviewsOut(summary=summarise(db, product_id),
                      reviews=[ReviewOut.model_validate(r) for r in rows])


@router.post("/{product_id}/reviews", response_model=ReviewOut, status_code=201)
def add_review(product_id: int, body: ReviewIn, request: Request,
               db: Session = Depends(get_db)) -> ReviewOut:
    _product_or_404(db, product_id)

    client = _client(request)
    if body.comment:
        duplicate = (
            db.query(Review.id)
            .filter(Review.product_id == product_id,
                    Review.client == client,
                    Review.comment == body.comment)
            .first()
        )
        if duplicate:
            raise HTTPException(status_code=409, detail="You have already posted this review.")
    if _rate_limited(client):
        raise HTTPException(status_code=429,
                            detail="Too many reviews from your connection. Please try again later.")

    review = Review(product_id=product_id, author=body.author, rating=body.rating,
                    comment=body.comment, client=client)
    db.add(review)
    db.commit()
    db.refresh(review)
    return ReviewOut.model_validate(review)


# ── Home page testimonials ─────────────────────────────────────────────────

featured_router = APIRouter(prefix="/api/reviews", tags=["reviews"])

#: A testimonial is a review worth showing off: positive and with words.
FEATURED_MIN_RATING = 4
FEATURED_LIMIT = 10


class FeaturedOut(ReviewOut):
    product_id: int
    product_name: str


@featured_router.get("/featured", response_model=list[FeaturedOut])
def featured_reviews(db: Session = Depends(get_db)) -> list[FeaturedOut]:
    """Recent visible reviews of 4 stars or more that include a comment."""
    rows = (
        db.query(Review, Product.name)
        .join(Product, Product.id == Review.product_id)
        .filter(Review.is_hidden.is_(False),
                Review.rating >= FEATURED_MIN_RATING,
                Review.comment != "")
        .order_by(Review.created_at.desc(), Review.id.desc())
        .limit(FEATURED_LIMIT)
        .all()
    )
    return [
        FeaturedOut(id=r.id, author=r.author, rating=int(r.rating), comment=r.comment,
                    created_at=r.created_at, product_id=r.product_id, product_name=name)
        for r, name in rows
    ]
