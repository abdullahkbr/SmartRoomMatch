"""Payment gateway routes — Safepay (hosted checkout)."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import Order, Product
from app.db.session import get_db
from app.security.order_access import NOT_FOUND, authorized_order
from app.services import safepay
from app.services.mailer import send_payment_update

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/payment/safepay", tags=["payment"])


REFUND_REQUIRED = "refund_required"


#: Order statuses that are over: payment on one of these is not a sale.
CLOSED_STATUSES = ("cancelled", "expired")
#: payment_status values of an order that has not been paid (a failed attempt
#: can be retried, so "rejected" holds its stock like "awaiting" does).
UNPAID_STATUSES = ("awaiting", "rejected")


class GatewayError(Exception):
    """Safepay could not be reached or answered with something unusable."""


def safepay_enabled() -> bool:
    s = get_settings()
    return bool(s.SAFEPAY_API_KEY.strip() and s.SAFEPAY_SECRET_KEY.strip())


def _api(path: str) -> str:
    return f"{get_settings().SAFEPAY_API_BASE.rstrip('/')}/{path}"


def _call(method: str, url: str, timeout: float | None = None, **kw) -> dict:
    """Safepay request. Errors never include the secret (it is not sent here)."""
    try:
        r = httpx.request(method, url, timeout=timeout or get_settings().SAFEPAY_TIMEOUT_S, **kw)
    except httpx.HTTPError as exc:
        raise GatewayError(type(exc).__name__) from None
    try:
        body = r.json()
    except ValueError:
        raise GatewayError(f"HTTP {r.status_code}, not JSON") from None
    if r.status_code != 200 or not isinstance(body, dict) or not isinstance(body.get("data"), dict):
        errors = (body.get("status") or {}).get("errors") if isinstance(body, dict) else None
        raise GatewayError(f"HTTP {r.status_code} {errors or ''}".strip())
    return body["data"]


def create_tracker(amount_rupees: float) -> dict:
    s = get_settings()
    return _call("POST", _api(safepay.INIT_PATH), json=safepay.init_body(
        api_key=s.SAFEPAY_API_KEY.strip(), amount_rupees=amount_rupees,
        environment=s.SAFEPAY_ENVIRONMENT.strip()))


def fetch_tracker(token: str) -> dict:
    return _call("GET", _api(safepay.TRACKER_PATH.format(tracker=token)), timeout=RECONCILE_TIMEOUT_S)


def _result_url(status: str, order_id: int | None, message: str = "") -> str:
    query = {"status": status}
    if order_id is not None:
        query["order"] = order_id
    if message:
        query["message"] = message[:200]
    return f"{get_settings().FRONTEND_URL.rstrip('/')}/pages/payment-result.html?{urlencode(query)}"


def _redirect(status: str, order_id: int | None, message: str = "") -> RedirectResponse:
    return RedirectResponse(_result_url(status, order_id, message), status_code=303)


# ── Start ───────────────────────────────────────────────────────────────────

class StartOut(BaseModel):
    order_id: int
    checkout_url: str | None = None
    payment_status: str
    total_amount: float


class OrderAccessIn(BaseModel):
    """Proof of ownership, sent in the body (never in the URL): the phone the
    order was placed with. Together with the order number in the path."""
    phone: str = Field(min_length=1, max_length=40)


def lock_order(db: Session, order_id: int) -> Order | None:
    """Re-read the order under a row lock, for one short write."""
    return (db.query(Order).filter(Order.id == order_id)
            .with_for_update().populate_existing().first())


@router.post("/{order_id}/start", response_model=StartOut, summary="Get a Safepay checkout link for an order")
def start_safepay(order_id: int, payload: OrderAccessIn, request: Request, db: Session = Depends(get_db)):
    if not safepay_enabled():
        raise HTTPException(status_code=503, detail="Safepay is not available right now.")
    # Order number + phone, or the same answer as for an order that does not exist.
    order = authorized_order(db, request, order_id, payload.phone)
    if order_has_expired(order):
        # Out of time, even if the background sweep has not got to it yet: settle
        # it now (paid after all, or expired) and carry on with its new state.
        expire_order(db, order.id)
    if order.payment_method != "safepay":
        raise HTTPException(status_code=400, detail="This order is not paid by Safepay.")
    if order.payment_status == "paid":
        return StartOut(order_id=order.id, payment_status="paid", total_amount=order.total_amount)
    if order.payment_status == REFUND_REQUIRED:
        raise HTTPException(status_code=409, detail=f"Order #{order.id} was cancelled and its payment is waiting "
                                                    f"to be refunded. Please contact us.")
    if order.status == "expired" or order_has_expired(order):
        # No new or retried payment once the time is up (an order still marked
        # pending here is one whose payment Safepay could not be asked about).
        raise HTTPException(status_code=409, detail=f"Order #{order.id} was not paid within "
                                                    f"{get_settings().ORDER_EXPIRY_MINUTES} minutes and has expired.")
    if order.status != "pending":
        raise HTTPException(status_code=409,
                            detail=f"Order #{order.id} is '{order.status}' and can no longer be paid.")

    s = get_settings()
    oid, total = order.id, order.total_amount
    seen_ref = order.payment_reference          # what this request saw; checked again under the lock
    token = None
    if order.payment_reference:
        # One live payment per order: reuse an unpaid tracker, and never open
        # a second one while the first may have been paid.
        try:
            existing = fetch_tracker(order.payment_reference)
        except GatewayError as exc:
            logger.warning("Safepay: order #%s, could not check tracker %s (%s).",
                           order.id, safepay.mask_ref(order.payment_reference), exc)
            raise HTTPException(status_code=502, detail="Could not reach Safepay. Please try again.")
        state = str(existing.get("state") or "")
        reusable = state == safepay.STARTED_STATE and not safepay.tracker_problem(
            existing, api_key=s.SAFEPAY_API_KEY.strip(), amount_rupees=order.total_amount,
            require_completed=False)
        if reusable:
            token = order.payment_reference
        elif state != safepay.STARTED_STATE and not safepay.failed_state(state):
            logger.warning("Safepay: order #%s tracker %s is in state %r; not opening another.",
                           order.id, safepay.mask_ref(order.payment_reference), state)
            raise HTTPException(status_code=409, detail="A payment for this order is already being processed. "
                                                        "If you were charged, it will be confirmed shortly.")

    status_now = order.payment_status
    if token is None:
        try:
            tracker = create_tracker(total)                  # network: no lock held
        except GatewayError as exc:
            logger.warning("Safepay: order #%s, could not create a payment (%s).", oid, exc)
            raise HTTPException(status_code=502, detail="Could not reach Safepay. Please try again.")
        new_token = str(tracker.get("token") or "")
        if not new_token.startswith("track_"):
            raise HTTPException(status_code=502, detail="Safepay did not return a payment.")

        locked = lock_order(db, oid)
        if locked is None:
            db.commit()
            raise HTTPException(status_code=404, detail=NOT_FOUND)
        if locked.payment_status == "paid":
            db.commit()
            return StartOut(order_id=oid, payment_status="paid", total_amount=total)
        if locked.payment_status == REFUND_REQUIRED or locked.status != "pending":
            state = locked.status
            db.commit()
            raise HTTPException(status_code=409, detail=f"Order #{oid} is '{state}' and can no longer be paid.")
        if locked.payment_reference and locked.payment_reference != seen_ref:
            token = locked.payment_reference                 # the first click's tracker wins
            status_now = locked.payment_status
            db.commit()
        else:
            locked.payment_reference = new_token
            locked.payment_status = "awaiting"
            try:
                db.commit()
            except IntegrityError:
                # The database refused: this tracker already belongs to another
                # order (uq_orders_safepay_reference). Never attach one payment to two orders.
                db.rollback()
                logger.error("Safepay: order #%s: tracker %s is already attached to another order.",
                             oid, safepay.mask_ref(new_token))
                raise HTTPException(status_code=502, detail="Could not start this payment. Please try again.")
            token, status_now = new_token, "awaiting"
            logger.info("Safepay: order #%s -> tracker %s, Rs.%.2f.", oid, safepay.mask_ref(token), total)

    url = safepay.checkout_url(
        checkout_base=s.SAFEPAY_CHECKOUT_BASE, token=token, environment=s.SAFEPAY_ENVIRONMENT.strip(),
        order_ref=safepay.order_ref(oid),
        redirect_url=f"{s.SAFEPAY_RETURN_URL}?{urlencode({'order': oid})}",
        cancel_url=f"{s.SAFEPAY_CANCEL_URL}?{urlencode({'order': oid})}",
        webhooks=bool(s.SAFEPAY_WEBHOOK_SECRET.strip()),
    )
    return StartOut(order_id=oid, checkout_url=url, payment_status=status_now, total_amount=total)


# ── Confirming ──────────────────────────────────────────────────────────────

def _confirm(db: Session, order: Order, token: str, *, quiet: bool = False,
             tracker: dict | None = None, notify: bool = True) -> str:
    """Mark ``order`` paid if Safepay's own record of ``token`` proves it."""
    if order.payment_status == REFUND_REQUIRED:
        return "refund"                                    # already flagged: nothing more to do
    if order.payment_status == "paid" and order.status not in CLOSED_STATUSES:
        return "success"                                   # duplicate return/webhook/check
    if token != order.payment_reference:
        logger.warning("Safepay: tracker %s is not order #%s's current one (%s).",
                       safepay.mask_ref(token), order.id, safepay.mask_ref(order.payment_reference))
        return "failed"
    s = get_settings()
    if tracker is None:
        try:
            tracker = fetch_tracker(token)
        except GatewayError as exc:
            logger.warning("Safepay: order #%s, tracker %s could not be checked (%s).",
                           order.id, safepay.mask_ref(token), exc)
            return "pending"
    state = tracker.get("state")
    problem = safepay.payment_problem(tracker, token=token, api_key=s.SAFEPAY_API_KEY.strip(),
                                      secret=s.SAFEPAY_SECRET_KEY.strip(), amount_rupees=order.total_amount)
    if problem:
        # A failed payment, or one for another merchant/amount/currency, is
        # final for this tracker; one that is merely not finished yet waits.
        wrong = safepay.tracker_problem(tracker, api_key=s.SAFEPAY_API_KEY.strip(),
                                        amount_rupees=order.total_amount, require_completed=False)
        # A completed transaction that does not match this order is final too.
        if problem.startswith(("transaction amount", "transaction currency", "transaction belongs")):
            wrong = wrong or problem
        if wrong or safepay.failed_state(state):
            logger.warning("Safepay: order #%s tracker %s rejected: %s.", order.id, safepay.mask_ref(token), wrong or problem)
            return _settle(db, order, token, "rejected", notify=notify)
        if not quiet:
            logger.info("Safepay: order #%s tracker %s not paid yet: %s.", order.id, safepay.mask_ref(token), problem)
        return "pending"
    txn = tracker.get("transaction") or {}
    result = _settle(db, order, token, "paid", notify=notify)
    if result == "success":
        logger.info("Safepay: order #%s settled as paid (tracker %s, state %s).",
                    order.id, safepay.mask_ref(token), state)
    return result


def _settle(db: Session, order: Order, token: str, outcome: str, *, notify: bool = True) -> str:
    """Write the verdict."""
    locked = lock_order(db, order.id)
    if locked is None:
        db.commit()
        return "failed"
    if locked.payment_status == REFUND_REQUIRED:
        db.commit()
        return "refund"                                    # duplicate: already flagged, already told
    # Verified paid, but the order is cancelled: a legacy row from before this
    # state existed ("paid" + "cancelled") is flagged now, like a new case.
    cancelled_and_paid = outcome == "paid" and locked.status in CLOSED_STATUSES
    if locked.payment_status == "paid" and not cancelled_and_paid:
        db.commit()
        return "success"
    if locked.payment_reference != token:
        db.commit()
        return "failed"
    if outcome == "rejected":
        locked.payment_status = "rejected"
        db.commit()
        return "failed"
    if cancelled_and_paid:
        locked.payment_status = REFUND_REQUIRED
        db.commit()
        logger.error("Safepay: order #%s was paid (tracker %s) AFTER it was %s: flagged %s; "
                     "refund it in Safepay by hand.", locked.id, safepay.mask_ref(token), locked.status, REFUND_REQUIRED)
        if notify:
            send_payment_update(locked)
        return "refund"
    locked.payment_status = "paid"
    db.commit()
    if notify:
        send_payment_update(locked)
    return "success"


def settle_before_cancel(db: Session, order: Order) -> None:
    """Before cancelling a Safepay order, ask Safepay whether it was paid."""
    if order.payment_method != "safepay" or order.payment_status in ("paid", REFUND_REQUIRED):
        return
    token = order.payment_reference
    if not token:
        return                                              # no payment was ever started
    if not safepay_enabled():
        raise HTTPException(status_code=503, detail="Safepay is not configured, so this order's payment "
                                                    "cannot be checked before cancelling.")
    try:
        tracker = fetch_tracker(token)
    except GatewayError as exc:
        logger.warning("Safepay: order #%s, could not check tracker %s before cancelling (%s).",
                       order.id, safepay.mask_ref(token), exc)
        raise HTTPException(status_code=502, detail="Could not check this order's payment with Safepay, "
                                                    "so it was not cancelled. Please try again.")
    # No "payment received" e-mail: the cancellation e-mail that follows tells
    # the customer the whole story once.
    _confirm(db, order, token, quiet=True, tracker=tracker, notify=False)


#: How many waiting orders one page load may check with Safepay, and how
#: long each check may take, so a slow Safepay cannot stall the page.
RECONCILE_MAX = 10
RECONCILE_TIMEOUT_S = 6.0


def _expirable(order, now: datetime, minutes: int) -> bool:
    """An unpaid Safepay order whose time to pay has run out."""
    return (order.payment_method == "safepay" and order.status == "pending"
            and order.payment_status in UNPAID_STATUSES
            and safepay.expiry_due(getattr(order, "created_at", None), now, minutes))


def order_has_expired(order, now: datetime | None = None) -> bool:
    """Whether ``order`` is an unpaid Safepay order past its time limit (not yet marked expired)."""
    return _expirable(order, now or datetime.now(timezone.utc), get_settings().ORDER_EXPIRY_MINUTES)


def expire_order(db: Session, order_id: int, *, now: datetime | None = None) -> str:
    """Expire one unpaid Safepay order whose time is up, releasing its stock once."""
    now = now or datetime.now(timezone.utc)
    minutes = get_settings().ORDER_EXPIRY_MINUTES
    order = db.query(Order).filter(Order.id == order_id).first()
    if order is None or not _expirable(order, now, minutes):
        db.commit()
        return "not_due"

    token = order.payment_reference
    if token:
        # The customer may have paid on Safepay and not come back yet: ask
        # first (no lock held). A paid order is a sale, not an expiry.
        if not safepay_enabled():
            logger.warning("Safepay: order #%s is due to expire but Safepay is not configured; left as is.", order_id)
            db.commit()
            return "unchecked"
        try:
            tracker = fetch_tracker(token)
        except GatewayError as exc:
            logger.warning("Safepay: order #%s is due to expire but its payment could not be checked (%s).",
                           order_id, exc)
            db.commit()
            return "unchecked"
        result = _confirm(db, order, token, quiet=True, tracker=tracker)
        if result == "success":
            return "paid"
        if result == "refund":
            return "not_due"

    locked = lock_order(db, order_id)
    if locked is None or not _expirable(locked, now, minutes):
        db.commit()                                         # paid, cancelled or expired meanwhile: nothing to do
        return "not_due"
    restored = []
    for line in sorted((locked.items or []), key=lambda l: l.get("product_id") or 0):   # same lock order everywhere
        product = (db.query(Product).filter(Product.id == line.get("product_id"))
                   .with_for_update().first())
        if product is not None:
            product.stock = int(product.stock or 0) + int(line.get("quantity", 1))
            restored.append(f"{product.name} +{line.get('quantity', 1)}")
    locked.status = "expired"
    db.commit()
    logger.info("Order #%s expired unpaid after %s min — stock restored: %s",
                order_id, minutes, ", ".join(restored) or "nothing")
    return "expired"


def reconcile(db: Session, orders) -> int:
    """Settle Safepay orders by asking Safepay, and expire the ones out of time."""
    enabled = safepay_enabled()
    now = datetime.now(timezone.utc)
    minutes = get_settings().ORDER_EXPIRY_MINUTES
    paid = 0
    handled = 0
    for order in orders:
        if handled >= RECONCILE_MAX:
            break
        try:
            if _expirable(order, now, minutes):
                handled += 1
                if expire_order(db, order.id, now=now) == "paid":
                    paid += 1
            elif (enabled and order.payment_method == "safepay" and order.payment_status == "awaiting"
                  # A closed order is checked too: a customer who paid on a page that was still
                  # open (and never came back) is found here and flagged for refund.
                  and order.status in ("pending",) + CLOSED_STATUSES and order.payment_reference):
                handled += 1
                if _confirm(db, order, order.payment_reference, quiet=True) == "success":
                    paid += 1
        except Exception as exc:                            # never break the page that asked
            logger.warning("Safepay: reconcile of order #%s failed (%s).", order.id, exc)
            try:
                db.rollback()                               # a failed statement leaves the session unusable until then
            except Exception:
                pass
    return paid


def _order_for_tracker(db: Session, token: str) -> Order | None:
    if not token:
        return None
    # No lock here: _confirm asks Safepay next, and locks only to write.
    return (db.query(Order)
            .filter(Order.payment_method == "safepay", Order.payment_reference == token)
            .first())


@router.api_route("/return", methods=["GET", "POST"], summary="Safepay redirect after payment")
async def safepay_return(request: Request, db: Session = Depends(get_db)):
    params = dict(request.query_params)
    if request.method == "POST":
        try:
            params.update({k: str(v) for k, v in (await request.form()).items()})
        except Exception:                                   # not a form body
            pass
    token, sig = params.get("tracker", ""), params.get("sig", "")
    claimed = params.get("order")
    claimed_id = int(claimed) if str(claimed or "").isdigit() else None

    # Anyone can open this URL: nothing in it counts until the signature does.
    if not safepay.verify_signature(token, sig, get_settings().SAFEPAY_SECRET_KEY.strip()):
        logger.warning("Safepay return with a bad or missing signature (order %r, tracker %s).",
                       claimed, safepay.mask_ref(token))
        return _redirect("failed", claimed_id, "The payment response could not be verified.")

    order = _order_for_tracker(db, token)
    if order is None:
        logger.warning("Safepay return for unknown tracker %s.", safepay.mask_ref(token))
        return _redirect("failed", claimed_id, "Order not found for this payment.")
    result = _confirm(db, order, token)
    message = {"pending": "We are confirming your payment with Safepay.",
               "failed": "The payment was not completed.",
               "refund": "This order was no longer open."}.get(result, "")
    return _redirect(result, order.id, message)


@router.get("/cancel", summary="The customer cancelled on Safepay")
def safepay_cancel(order: int | None = None):
    # Nothing changes: the order keeps its stock and can be paid again.
    return _redirect("cancelled", order, "You cancelled the payment.")


#: Largest webhook body read. Safepay's events are a few hundred bytes; anything
#: bigger is not one of them, and unsigned callers must not make us buffer it.
WEBHOOK_MAX_BYTES = 64 * 1024


async def _read_capped(request: Request, limit: int) -> bytes | None:
    """The request body, or None as soon as it is known to exceed ``limit`` bytes."""
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > limit:
        return None
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > limit:
            return None
    return bytes(body)


@router.post("/webhook", summary="Safepay webhook (signed)")
async def safepay_webhook(request: Request, db: Session = Depends(get_db)):
    """Safepay's signed notification: only a pointer to a tracker, never proof."""
    secret = get_settings().SAFEPAY_WEBHOOK_SECRET.strip()
    if not secret:
        raise HTTPException(status_code=404, detail="Webhooks are not configured.")
    signature = request.headers.get("x-sfpy-signature", "").strip()
    if not signature:
        logger.warning("Safepay webhook without a signature.")
        raise HTTPException(status_code=401, detail="Invalid signature.")
    raw = await _read_capped(request, WEBHOOK_MAX_BYTES)
    if raw is None:
        logger.warning("Safepay webhook body too large; ignored.")
        raise HTTPException(status_code=413, detail="Request too large.")
    try:
        body = json.loads(raw)
    except ValueError:
        raise HTTPException(status_code=400, detail="Expected JSON.")
    data = body.get("data") if isinstance(body, dict) else None
    if not isinstance(data, dict) or not safepay.verify_webhook(data, signature, secret):
        logger.warning("Safepay webhook with a bad signature.")
        raise HTTPException(status_code=401, detail="Invalid signature.")
    token = str(data.get("tracker") or data.get("token") or "")
    order = _order_for_tracker(db, token)
    if order is None:
        logger.info("Safepay webhook for a tracker that matches no order; ignored.")
        return {"ok": True}
    return {"ok": True, "result": _confirm(db, order, token)}


class StatusOut(BaseModel):
    order_id: int
    payment_status: str
    total_amount: float
    status: str
    #: The order's own state (pending, cancelled, expired, ...), so the result
    #: page can say why a payment is closed. Nothing personal.
    order_status: str = ""


@router.post("/{order_id}/status", response_model=StatusOut, summary="Where a Safepay payment stands")
def safepay_status(order_id: int, payload: OrderAccessIn, request: Request, db: Session = Depends(get_db)):
    # POST, not GET: the phone is in the body, so it never reaches a URL or a log.
    order = authorized_order(db, request, order_id, payload.phone)
    if order.payment_method != "safepay":
        raise HTTPException(status_code=400, detail="This order is not paid by Safepay.")
    reconcile(db, [order])                                  # asks Safepay while awaiting; no lock held
    status = {"paid": "paid", "rejected": "failed", REFUND_REQUIRED: "refund"}.get(order.payment_status, "pending")
    if status == "paid" and order.status in CLOSED_STATUSES:
        status = "refund"            # a payment on a cancelled/expired order is never "paid" to the customer
    if order.status != "pending" and status not in ("paid", "refund"):
        status = "closed"
    return StatusOut(order_id=order.id, payment_status=order.payment_status,
                     total_amount=order.total_amount, status=status, order_status=order.status)
