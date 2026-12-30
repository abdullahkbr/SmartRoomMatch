"""The receipt for an order, built only from what the order row stores."""

from __future__ import annotations

from datetime import datetime, timezone

#: Order statuses that end an order. Same set the payment code uses.
CLOSED = ("cancelled", "expired")

METHOD_LABELS = {
    "cod": "Cash on Delivery",
    "safepay": "Safepay",
    "nayapay": "NayaPay (retired)",
    "jazzcash": "JazzCash (retired)",
    "easypaisa": "EasyPaisa",
}

ORDER_STATUS_LABELS = {
    "pending": "Order placed",
    "confirmed": "Confirmed",
    "shipped": "Shipped",
    "delivered": "Delivered",
    "cancelled": "Cancelled",
    "expired": "Expired (not paid in time)",
}

_EPS = 0.005


def receipt_number(order_id: int) -> str:
    """A fixed reference derived from the order id, so it never changes or needs storing separately."""
    return f"RF-{int(order_id):06d}"


def payment_summary(method: str, payment_status: str, order_status: str) -> dict:
    """{key, label, is_paid, notice}: the customer-facing truth about payment."""
    closed = order_status in CLOSED
    paid_on_closed = payment_status in ("paid", "refund_required") and closed

    if payment_status == "refund_required" or paid_on_closed:
        return dict(key="refund_pending", is_paid=False,
                    label=f"Payment received, but the order was {order_status}. A refund is being arranged — please contact us.",
                    notice="This is not a valid proof of purchase.")
    if method == "cod":
        if closed:
            return dict(key="cancelled", is_paid=False,
                        label=f"Order {order_status} — no payment is due.",
                        notice="This is not proof of payment.")
        return dict(key="cod_due", is_paid=False,
                    label="Cash on Delivery — to be paid when the order is delivered.",
                    notice="Payment has not been collected yet.")
    if payment_status == "paid":
        return dict(key="paid", is_paid=True,
                    label=f"Paid via {METHOD_LABELS.get(method, method.title())}.", notice="")
    if closed:
        return dict(key="not_paid_closed", is_paid=False,
                    label=f"Not paid — order {order_status}.", notice="This is not proof of payment.")
    if payment_status == "awaiting":
        return dict(key="awaiting", is_paid=False, label="Awaiting payment — not paid yet.",
                    notice="This is not proof of payment.")
    if payment_status == "rejected":
        return dict(key="failed", is_paid=False, label="Payment failed — not paid. You can try again.",
                    notice="This is not proof of payment.")
    return dict(key="unconfirmed", is_paid=False, label="Payment not confirmed.",
                notice="This is not proof of payment.")


def _title(summary: dict, order_status: str) -> str:
    if summary["is_paid"]:
        return "Payment receipt"
    if summary["key"] == "cod_due":
        return "Order receipt"
    return "Order summary"


def build_receipt(order) -> dict:
    items = []
    subtotal = 0.0
    for i in order.items or []:
        qty = max(1, int(i.get("quantity", 1) or 1))
        unit = float(i.get("price", 0) or 0)
        line = round(unit * qty, 2)
        subtotal += line
        items.append({"name": str(i.get("name", "")), "unit_price": unit, "quantity": qty, "line_total": line})
    subtotal = round(subtotal, 2)
    total = round(float(order.total_amount), 2)
    placed = order.created_at
    if isinstance(placed, datetime) and placed.tzinfo is None:
        placed = placed.replace(tzinfo=timezone.utc)

    # UC-12: the coupon and rupees taken off, exactly as stored with the order
    # (null for orders placed without one, and for every older order).
    code = getattr(order, "discount_code", None)
    raw_discount = getattr(order, "discount_amount", None)
    discount = round(float(raw_discount), 2) if raw_discount is not None else 0.0
    expected = round(subtotal - discount, 2)

    summary = payment_summary(order.payment_method, order.payment_status, order.status)
    return {
        "receipt_number": receipt_number(order.id),
        "order_id": order.id,
        "title": _title(summary, order.status),
        "order_date": placed.isoformat() if placed else None,
        "order_status": order.status,
        "order_status_label": ORDER_STATUS_LABELS.get(order.status, order.status.title()),
        "items": items,
        "subtotal": subtotal,
        "discount": {"code": code, "amount": discount} if (code or discount) else None,
        # Anything the stored lines and discount do not explain is shown, not hidden.
        "adjustments": round(total - expected, 2) if abs(total - expected) > _EPS else 0.0,
        "total": total,
        "refund_due": total if summary["key"] == "refund_pending" else None,
        "currency": "PKR",
        "customer": {
            "name": order.customer_name,
            "email": order.customer_email,
            "phone": order.customer_phone,
            "address": order.shipping_address,
        },
        "payment": {
            "method": order.payment_method,
            "method_label": METHOD_LABELS.get(order.payment_method, str(order.payment_method).title()),
            "status": order.payment_status,
            **summary,
        },
    }
