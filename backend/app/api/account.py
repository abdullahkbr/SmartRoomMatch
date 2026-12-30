"""Optional customer accounts: sign-up, sign-in, favourites and saved room designs.

Guest use is untouched: nothing here is needed to browse, scan, lay out a room
or check out. Every route below the sign-in routes works only on the signed-in
customer's own rows; another customer's id is answered with "not found", the
same as an id that does not exist.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.layout import _UPLOAD_ID
from app.db.models import Customer, CustomerDesign, CustomerFavorite, CustomerSession, Product
from app.db.session import get_db
from app.security import customer_auth as auth
from app.security.customer_auth import Authed, require_customer
from app.security.passwords import hash_password, password_problem, spend_time_like_a_check, verify_password
from app.security.rate_limit import client_key

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/account", tags=["account"])

MAX_FAVORITES = 100          # the same cap the browser's own list has
MAX_DESIGNS = 50
MAX_PLACEMENTS = 200
MAX_LAYOUT_BYTES = 512 * 1024
_NO_CONTROL = re.compile(r"[\x00-\x1f\x7f]")

BAD_LOGIN = "Incorrect e-mail or password."
NOT_FOUND = "Design not found."


# ── Schemas ───────────────────────────────────────────────────────────────

def _clean_name(v: str, what: str = "name") -> str:
    v = " ".join(v.split())
    if not 1 <= len(v) <= 100 or _NO_CONTROL.search(v):
        raise ValueError(f"Enter a {what} of 1 to 100 characters.")
    return v


class RegisterIn(BaseModel):
    name: str
    email: EmailStr
    password: str = Field(max_length=200)

    @field_validator("name")
    @classmethod
    def _name(cls, v):
        return _clean_name(v)


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(max_length=200)


class ProfileIn(BaseModel):
    name: str

    @field_validator("name")
    @classmethod
    def _name(cls, v):
        return _clean_name(v)


class PasswordIn(BaseModel):
    current_password: str = Field(max_length=200)
    new_password: str = Field(max_length=200)


class CustomerOut(BaseModel):
    id: int
    name: str
    email: str
    created_at: datetime | None = None

    model_config = {"from_attributes": True}


class SessionOut(BaseModel):
    token: str
    expires_at: datetime
    customer: CustomerOut


class FavoritesOut(BaseModel):
    ids: list[int]


class DesignIn(BaseModel):
    name: str
    upload_id: str = Field(pattern=_UPLOAD_ID)
    layout: dict[str, Any]

    @field_validator("name")
    @classmethod
    def _name(cls, v):
        return _clean_name(v, "design name")


class DesignUpdateIn(BaseModel):
    name: str | None = None
    layout: dict[str, Any] | None = None

    @field_validator("name")
    @classmethod
    def _name(cls, v):
        return None if v is None else _clean_name(v, "design name")


class DesignSummary(BaseModel):
    id: int
    name: str
    upload_id: str
    pieces: int
    room: dict[str, Any] | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class DesignOut(DesignSummary):
    layout: dict[str, Any]


# ── Sign up, sign in, sign out ────────────────────────────────────────────

def _session_out(db: Session, customer: Customer) -> SessionOut:
    token, expires = auth.issue_session(db, customer)
    return SessionOut(token=token, expires_at=expires, customer=CustomerOut.model_validate(customer))


@router.post("/register", response_model=SessionOut, status_code=201, summary="Create an account")
def register(payload: RegisterIn, request: Request, db: Session = Depends(get_db)):
    if not auth.register_limiter.allow(client_key(request)):
        raise HTTPException(status_code=429, detail="Too many sign-ups from here. Try again later.",
                            headers={"Retry-After": str(auth.REGISTER_WINDOW_S)})
    email = str(payload.email).strip().lower()
    problem = password_problem(payload.password, email)
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    if db.query(Customer.id).filter(Customer.email == email).first():
        raise HTTPException(status_code=409, detail="An account with this e-mail already exists. Sign in instead.")
    customer = Customer(email=email, name=payload.name, password_hash=hash_password(payload.password),
                        last_login_at=datetime.now(timezone.utc))
    db.add(customer)
    try:
        db.commit()
    except IntegrityError:                      # two sign-ups with one e-mail at once
        db.rollback()
        raise HTTPException(status_code=409, detail="An account with this e-mail already exists. Sign in instead.") from None
    db.refresh(customer)
    logger.info("Customer account #%s created.", customer.id)
    return _session_out(db, customer)


@router.post("/login", response_model=SessionOut, summary="Sign in")
def login(payload: LoginIn, request: Request, db: Session = Depends(get_db)):
    email = str(payload.email).strip().lower()
    ip, acct = client_key(request), auth.account_key(email)
    if auth.login_ip_limiter.blocked(ip) or auth.login_account_limiter.blocked(acct):
        raise HTTPException(status_code=429, detail="Too many failed attempts. Try again in 15 minutes.",
                            headers={"Retry-After": str(auth.LOGIN_WINDOW_S)})
    customer = db.query(Customer).filter(Customer.email == email).first()
    if customer is not None:
        ok = verify_password(payload.password, customer.password_hash)
    else:
        spend_time_like_a_check(payload.password)   # an unknown e-mail takes as long as a wrong password
        ok = False
    if not ok:
        auth.login_ip_limiter.record(ip)
        auth.login_account_limiter.record(acct)
        raise HTTPException(status_code=401, detail=BAD_LOGIN)   # one answer: never says which part was wrong
    auth.login_account_limiter.clear(acct)
    customer.last_login_at = datetime.now(timezone.utc)
    return _session_out(db, customer)


@router.post("/logout", status_code=204, summary="Sign out this browser")
def logout(who: Authed = Depends(require_customer), db: Session = Depends(get_db)):
    db.query(CustomerSession).filter(CustomerSession.id == who.session_id).delete(synchronize_session=False)
    db.commit()
    return Response(status_code=204)


# ── Profile ───────────────────────────────────────────────────────────────

@router.get("/me", response_model=CustomerOut, summary="The signed-in customer")
def me(who: Authed = Depends(require_customer)):
    return who.customer


@router.patch("/me", response_model=CustomerOut, summary="Change the display name")
def update_me(payload: ProfileIn, who: Authed = Depends(require_customer), db: Session = Depends(get_db)):
    who.customer.name = payload.name
    db.commit()
    db.refresh(who.customer)
    return who.customer


@router.post("/password", status_code=204, summary="Change the password (signs out the other browsers)")
def change_password(payload: PasswordIn, request: Request, who: Authed = Depends(require_customer),
                    db: Session = Depends(get_db)):
    customer = who.customer
    acct = auth.account_key(customer.email)
    if auth.login_account_limiter.blocked(acct):
        raise HTTPException(status_code=429, detail="Too many failed attempts. Try again in 15 minutes.",
                            headers={"Retry-After": str(auth.LOGIN_WINDOW_S)})
    if not verify_password(payload.current_password, customer.password_hash):
        auth.login_account_limiter.record(acct)
        raise HTTPException(status_code=403, detail="Your current password is not right.")
    problem = password_problem(payload.new_password, customer.email)
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    customer.password_hash = hash_password(payload.new_password)
    db.query(CustomerSession).filter(CustomerSession.customer_id == customer.id,
                                     CustomerSession.id != who.session_id).delete(synchronize_session=False)
    db.commit()
    return Response(status_code=204)


# ── Favourites ────────────────────────────────────────────────────────────

def _favorite_ids(db: Session, customer_id: int) -> list[int]:
    rows = (db.query(CustomerFavorite.product_id).filter(CustomerFavorite.customer_id == customer_id)
            .order_by(CustomerFavorite.created_at, CustomerFavorite.product_id).all())
    return [r[0] for r in rows]


@router.get("/favorites", response_model=FavoritesOut, summary="This customer's favourite product ids")
def list_favorites(who: Authed = Depends(require_customer), db: Session = Depends(get_db)):
    return FavoritesOut(ids=_favorite_ids(db, who.customer.id))


@router.put("/favorites/{product_id}", response_model=FavoritesOut, summary="Add a favourite (no change if it is there)")
def add_favorite(product_id: int, who: Authed = Depends(require_customer), db: Session = Depends(get_db)):
    if not 1 <= product_id <= 2147483647:
        raise HTTPException(status_code=404, detail="Product not found.")
    product = db.get(Product, product_id)
    if product is None or product.is_hidden:
        raise HTTPException(status_code=404, detail="Product not found.")
    ids = _favorite_ids(db, who.customer.id)
    if product_id not in ids:
        if len(ids) >= MAX_FAVORITES:
            raise HTTPException(status_code=409, detail=f"You can keep up to {MAX_FAVORITES} favourites. Remove one first.")
        db.execute(pg_insert(CustomerFavorite).values(customer_id=who.customer.id, product_id=product_id)
                   .on_conflict_do_nothing())
        db.commit()
        ids = _favorite_ids(db, who.customer.id)
    return FavoritesOut(ids=ids)


@router.delete("/favorites/{product_id}", response_model=FavoritesOut, summary="Remove a favourite")
def remove_favorite(product_id: int, who: Authed = Depends(require_customer), db: Session = Depends(get_db)):
    db.query(CustomerFavorite).filter(CustomerFavorite.customer_id == who.customer.id,
                                      CustomerFavorite.product_id == product_id).delete(synchronize_session=False)
    db.commit()
    return FavoritesOut(ids=_favorite_ids(db, who.customer.id))


# ── Saved room designs ────────────────────────────────────────────────────

def _checked_layout(layout: dict[str, Any]) -> dict[str, Any]:
    """The editor's layout, kept exactly as sent; only its shape and size are checked."""
    placements = layout.get("placements")
    if not isinstance(placements, list) or len(placements) > MAX_PLACEMENTS or not all(isinstance(p, dict) for p in placements):
        raise HTTPException(status_code=422, detail=f"A design needs a list of furniture (at most {MAX_PLACEMENTS} pieces).")
    if not isinstance(layout.get("room"), dict):
        raise HTTPException(status_code=422, detail="A design needs the room's size.")
    if len(json.dumps(layout, separators=(",", ":"))) > MAX_LAYOUT_BYTES:
        raise HTTPException(status_code=413, detail="This design is too large to save.")
    return layout


def _summary(d: CustomerDesign) -> dict[str, Any]:
    layout = d.layout if isinstance(d.layout, dict) else {}
    placements = layout.get("placements")
    room = layout.get("room")
    return {"id": d.id, "name": d.name, "upload_id": d.upload_id,
            "pieces": len(placements) if isinstance(placements, list) else 0,
            "room": room if isinstance(room, dict) else None,
            "created_at": d.created_at, "updated_at": d.updated_at}


def _own_design(db: Session, who: Authed, design_id: int) -> CustomerDesign:
    """The design if it is this customer's; otherwise "not found", exactly as for an id that does not exist."""
    design = (db.query(CustomerDesign)
              .filter(CustomerDesign.id == design_id, CustomerDesign.customer_id == who.customer.id).first())
    if design is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return design


@router.get("/designs", response_model=list[DesignSummary], summary="This customer's saved designs, newest first")
def list_designs(who: Authed = Depends(require_customer), db: Session = Depends(get_db)):
    rows = (db.query(CustomerDesign).filter(CustomerDesign.customer_id == who.customer.id)
            .order_by(CustomerDesign.updated_at.desc(), CustomerDesign.id.desc()).limit(MAX_DESIGNS).all())
    return [_summary(d) for d in rows]


@router.post("/designs", response_model=DesignOut, status_code=201, summary="Save a design to this account")
def create_design(payload: DesignIn, who: Authed = Depends(require_customer), db: Session = Depends(get_db)):
    layout = _checked_layout(payload.layout)
    count = db.query(func.count(CustomerDesign.id)).filter(CustomerDesign.customer_id == who.customer.id).scalar()
    if count >= MAX_DESIGNS:
        raise HTTPException(status_code=409, detail=f"You can keep up to {MAX_DESIGNS} saved designs. Delete one first.")
    design = CustomerDesign(customer_id=who.customer.id, name=payload.name, upload_id=payload.upload_id, layout=layout)
    db.add(design)
    db.commit()
    db.refresh(design)
    return {**_summary(design), "layout": design.layout}


@router.get("/designs/{design_id}", response_model=DesignOut, summary="One saved design, with its layout")
def get_design(design_id: int, who: Authed = Depends(require_customer), db: Session = Depends(get_db)):
    design = _own_design(db, who, design_id)
    return {**_summary(design), "layout": design.layout}


@router.put("/designs/{design_id}", response_model=DesignOut, summary="Rename a design and/or replace its layout")
def update_design(design_id: int, payload: DesignUpdateIn, who: Authed = Depends(require_customer),
                  db: Session = Depends(get_db)):
    design = _own_design(db, who, design_id)
    if payload.name is None and payload.layout is None:
        raise HTTPException(status_code=422, detail="Nothing to change.")
    if payload.name is not None:
        design.name = payload.name
    if payload.layout is not None:
        design.layout = _checked_layout(payload.layout)
    design.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(design)
    return {**_summary(design), "layout": design.layout}


@router.delete("/designs/{design_id}", status_code=204, summary="Delete a saved design")
def delete_design(design_id: int, who: Authed = Depends(require_customer), db: Session = Depends(get_db)):
    design = _own_design(db, who, design_id)
    db.delete(design)
    db.commit()
    return Response(status_code=204)
