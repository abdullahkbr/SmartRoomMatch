"""POST /api/feedback — a shopper's verdict on a recommendation."""

import logging
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.models import Feedback, Product
from app.db.session import get_db
from app.services.recommendation_service import active_service

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/feedback", tags=["feedback"])


class FeedbackIn(BaseModel):
    upload_id: str = Field(min_length=8, max_length=40, pattern=r"^[A-Za-z0-9_-]+$")
    product_id: int
    vote: Literal[-1, 0, 1]


class FeedbackOut(BaseModel):
    vote: int
    # Whether the room was still in memory, i.e. whether this vote will be
    # weighted by room similarity rather than counted only globally.
    room_matched: bool


@router.post("", response_model=FeedbackOut)
def post_feedback(body: FeedbackIn, db: Session = Depends(get_db)) -> FeedbackOut:
    if db.query(Product.id).filter(Product.id == body.product_id).first() is None:
        raise HTTPException(status_code=404, detail="Unknown product.")

    row = (
        db.query(Feedback)
        .filter(Feedback.upload_id == body.upload_id, Feedback.product_id == body.product_id)
        .first()
    )
    if body.vote == 0:
        if row is not None:
            db.delete(row)
            db.commit()
        return FeedbackOut(vote=0, room_matched=False)

    service = active_service()
    vec = service.room_vector(body.upload_id) if service else None
    blob = vec.astype("float32").tobytes() if vec is not None else None

    if row is None:
        row = Feedback(upload_id=body.upload_id, product_id=body.product_id,
                       vote=body.vote, room_embedding=blob)
        db.add(row)
    else:
        row.vote = body.vote
        if blob is not None:
            row.room_embedding = blob
    db.commit()
    return FeedbackOut(vote=body.vote, room_matched=blob is not None)
