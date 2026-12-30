"""Order confirmation email."""

from __future__ import annotations

import html
import logging
import smtplib
import ssl
import unicodedata
from email.message import EmailMessage
from email.utils import formataddr

from app.config import get_settings

logger = logging.getLogger(__name__)


def _display_name(value) -> str:
    """A customer's name as it may appear in an email header.

    A header is one line. Python's email library refuses a header value that
    holds a CR or LF, which made the whole email fail for a name typed with a
    line break, and it lets other control characters through. Each control or
    line-separator character becomes a space and runs of whitespace collapse, so
    the name stays readable. Letters, apostrophes and every other script
    (Urdu, accents, joiners) are kept. Only the header copy is changed: the
    stored name and the email bodies keep what the customer typed.
    """
    text = "" if value is None else str(value)
    text = "".join(" " if unicodedata.category(c) in ("Cc", "Zl", "Zp") else c for c in text)
    return " ".join(text.split())


def _recipient(order) -> str:
    """The To: header for an order's customer."""
    return formataddr((_display_name(order.customer_name), order.customer_email))


def _h(value) -> str:
    """Text from a customer, the catalogue or the database, made safe to put in an HTML email.

    Every dynamic value in an HTML body goes through this. The plain-text body
    is not HTML, so it keeps the raw text. quote=True also covers values placed
    inside an attribute, not only element text.
    """
    return html.escape("" if value is None else str(value), quote=True)

#: Never hold a request open longer than this waiting on a mail server.
_TIMEOUT_S = 10


def _masked(email: str | None) -> str:
    """An address as logs show it ("a***@example.com"): enough to tell two
    customers apart, without keeping their address in log files."""
    local, sep, domain = str(email or "").partition("@")
    return f"{local[:1]}***{sep}{domain}" if sep else "***"


def is_configured() -> bool:
    s = get_settings()
    return bool(s.MAIL_ENABLED and s.SMTP_HOST and s.MAIL_FROM)


def _money(amount: float) -> str:
    # Whole rupees as before; a discounted total can carry paisa, which must
    # not be rounded away in front of a customer who is about to pay it.
    amount = float(amount)
    return f"Rs. {amount:,.0f}" if round(amount, 2) == round(amount) else f"Rs. {amount:,.2f}"


def _build_message(order) -> EmailMessage:
    settings = get_settings()
    msg = EmailMessage()
    msg["Subject"] = f"Order #{order.id} received — RoomFit"
    msg["From"] = formataddr((settings.MAIL_FROM_NAME, settings.MAIL_FROM))
    msg["To"] = _recipient(order)

    lines = [f"  - {i['name']} x{i.get('quantity', 1)}  {_money(i['price'] * i.get('quantity', 1))}"
             for i in (order.items or [])]
    payment = {"cod": "Cash on Delivery", "nayapay": "NayaPay", "jazzcash": "JazzCash",
               "safepay": "Safepay", "easypaisa": "EasyPaisa"}.get(order.payment_method, order.payment_method)
    pay_note = ""
    if order.payment_method == "nayapay":
        pay_note = (
            f"We will confirm your order as soon as we have matched your NayaPay\n"
            f"payment (transaction ID {order.payment_reference}) to our account.\n\n"
        )
    elif order.payment_method == "safepay":
        pay_note = (
            "Complete the payment on the Safepay page you were taken to. We\n"
            "will email you as soon as Safepay confirms it.\n\n"
        )

    msg.set_content(
        f"Hi {order.customer_name},\n\n"
        f"Thanks for your order. We have it, and we will email you again\n"
        f"as soon as it is confirmed.\n\n"
        f"Order number: #{order.id}\n"
        f"{_discount_text(order)}"
        f"Total: {_money(order.total_amount)}\n"
        f"Payment: {payment}\n"
        f"Delivering to:\n{order.shipping_address}\n\n"
        f"Items\n" + "\n".join(lines) + "\n\n"
        f"{pay_note}"
        f"You can check on it any time using your phone number, {order.customer_phone},\n"
        f"on the Track Order page.\n\n"
        f"— RoomFit\n"
    )

    # An HTML alternative for clients that prefer it; the plain text above
    # stays the source of truth for anything that does not render HTML.
    rows = "".join(
        f"<tr><td style='padding:6px 0'>{_h(i['name'])} &times;{_h(i.get('quantity', 1))}</td>"
        f"<td style='padding:6px 0;text-align:right'>{_money(i['price'] * i.get('quantity', 1))}</td></tr>"
        for i in (order.items or [])
    )
    msg.add_alternative(
        f"""<html><body style="font-family:system-ui,sans-serif;color:#241D17">
        <h2 style="color:#A67C3D;margin:0 0 .3rem">Order #{_h(order.id)} received</h2>
        <p>Hi {_h(order.customer_name)}, thanks for your order — we will email you again once it is confirmed.</p>
        <table style="width:100%;max-width:480px;border-collapse:collapse">{rows}{_discount_html(order)}
          <tr><td style="padding:10px 0;border-top:1px solid #E4DCD0"><strong>Total</strong></td>
              <td style="padding:10px 0;border-top:1px solid #E4DCD0;text-align:right">
              <strong>{_money(order.total_amount)}</strong></td></tr>
        </table>
        <p><strong>Payment:</strong> {_h(payment)}{(" &mdash; awaiting verification of transaction " + _h(order.payment_reference)) if order.payment_method == "nayapay" else ""}<br>
           <strong>Delivering to:</strong><br>{_h(order.shipping_address).replace(chr(10), '<br>')}</p>
        <p style="color:#5C5147;font-size:14px">Track it any time with your phone number,
           {_h(order.customer_phone)}, on the Track Order page.</p>
        </body></html>""",
        subtype="html",
    )
    return msg


def _deliver(message: EmailMessage) -> None:
    """Connect, secure, authenticate, send. Raises on any failure."""
    settings = get_settings()
    if settings.SMTP_USE_SSL:
        server = smtplib.SMTP_SSL(settings.SMTP_HOST, settings.SMTP_PORT,
                                  timeout=_TIMEOUT_S, context=ssl.create_default_context())
    else:
        server = smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=_TIMEOUT_S)
    with server:
        if settings.SMTP_USE_TLS and not settings.SMTP_USE_SSL:
            server.starttls(context=ssl.create_default_context())
        if settings.SMTP_USER:
            server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
        server.send_message(message)


def _discount_lines(order):
    """(code, discount, subtotal) when a coupon was applied, else None. From the stored order only."""
    amount = getattr(order, "discount_amount", None)
    if amount is None or float(amount) <= 0:
        return None
    discount = float(amount)
    return getattr(order, "discount_code", None) or "", discount, float(order.total_amount) + discount


def _discount_text(order) -> str:
    d = _discount_lines(order)
    if d is None:
        return ""
    code, discount, subtotal = d
    return (f"Subtotal: {_money(subtotal)}\n"
            f"Discount{f' ({code})' if code else ''}: -{_money(discount)}\n")


def _discount_html(order) -> str:
    d = _discount_lines(order)
    if d is None:
        return ""
    code, discount, subtotal = d
    label = f"Discount ({_h(code)})" if code else "Discount"
    return (f"<tr><td style='padding:6px 0'>Subtotal</td><td style='padding:6px 0;text-align:right'>{_money(subtotal)}</td></tr>"
            f"<tr><td style='padding:6px 0'>{label}</td><td style='padding:6px 0;text-align:right'>-{_money(discount)}</td></tr>")


def send_order_confirmation(order) -> bool:
    """Email the customer their confirmation. Returns whether it went out."""
    if not is_configured():
        logger.info("Order #%s: email not configured — skipping confirmation.", order.id)
        return False

    try:
        _deliver(_build_message(order))
        logger.info("Order #%s: confirmation emailed to %s", order.id, _masked(order.customer_email))
        return True
    except Exception as exc:
        logger.warning("Order #%s: confirmation email failed (non-fatal): %s", order.id, exc)
        return False


#: What each status means to the customer, in their words rather than ours.
_STATUS_COPY = {
    "confirmed": ("confirmed",
                  "Your order is confirmed and is being prepared for dispatch."),
    "shipped":   ("on its way",
                  "Your order has left us and is on its way to you."),
    "delivered": ("delivered",
                  "Your order has been delivered. We hope it fits beautifully."),
    "cancelled": ("cancelled",
                  "Your order has been cancelled. If this is unexpected, reply to this email."),
}


def send_status_update(order) -> bool:
    """Tell the customer their order moved."""
    copy = _STATUS_COPY.get(order.status)
    if copy is None:
        return False
    if not is_configured():
        logger.info("Order #%s -> %s: email not configured, no notice sent.",
                    order.id, order.status)
        return False

    headline, body = copy
    if order.status == "cancelled" and getattr(order, "payment_status", None) == "refund_required":
        # Paid and then cancelled: the customer's money is still with Safepay.
        body = ("Your order has been cancelled. We had received your payment for it, and it "
                f"needs to be refunded to you: {_money(order.total_amount)}, the amount you paid. "
                "Please reply to this email so we can arrange it.")
    settings = get_settings()
    try:
        msg = EmailMessage()
        msg["Subject"] = f"Order #{order.id} {headline} — RoomFit"
        msg["From"] = formataddr((settings.MAIL_FROM_NAME, settings.MAIL_FROM))
        msg["To"] = _recipient(order)
        msg.set_content(
            f"Hi {order.customer_name},\n\n"
            f"{body}\n\n"
            f"Order number: #{order.id}\n"
            f"Total: {_money(order.total_amount)}\n\n"
            f"Track it any time with your phone number, {order.customer_phone}.\n\n"
            f"— RoomFit\n"
        )
        msg.add_alternative(
            f"""<html><body style="font-family:system-ui,sans-serif;color:#241D17">
            <h2 style="color:#A67C3D;margin:0 0 .3rem">Order #{_h(order.id)} {_h(headline)}</h2>
            <p>Hi {_h(order.customer_name)}, {_h(body)}</p>
            <p><strong>Total:</strong> {_money(order.total_amount)}</p>
            <p style="color:#5C5147;font-size:14px">Track it any time with your phone
               number, {_h(order.customer_phone)}.</p>
            </body></html>""",
            subtype="html",
        )
        _deliver(msg)
        logger.info("Order #%s -> %s: notice emailed to %s",
                    order.id, order.status, _masked(order.customer_email))
        return True
    except Exception as exc:
        logger.warning("Order #%s -> %s: status email failed (non-fatal): %s",
                       order.id, order.status, exc)
        return False


def send_payment_update(order) -> bool:
    """Tell a NayaPay customer whether their payment was matched, or a Safepay customer that their payment went through."""
    if order.payment_method == "safepay":
        # A failed Safepay payment is shown on screen with a retry button;
        # an email about it would only arrive after the customer has moved on.
        if order.payment_status not in ("paid", "refund_required"):
            return False
    elif order.payment_method != "nayapay" or order.payment_status not in ("paid", "rejected"):
        return False
    if not is_configured():
        logger.info("Order #%s payment %s: email not configured, no notice sent.",
                    order.id, order.payment_status)
        return False

    if order.payment_method == "safepay" and order.payment_status == "refund_required":
        # The order was cancelled before this payment arrived. Say exactly
        # that, and do not say a refund has been made: it has not.
        why = ("had already expired because it was not paid in time"
               if order.status == "expired" else "had already been cancelled")
        headline = ("payment received for an expired order" if order.status == "expired"
                    else "payment received for a cancelled order")
        body = (f"Safepay has confirmed a payment for order #{order.id}, but this "
                f"order {why}, so it will not be delivered. The payment "
                f"needs to be refunded to you: {_money(order.total_amount)}, the amount you paid. "
                f"Please reply to this email so we can arrange it.")
    elif order.payment_method == "safepay":
        headline = "payment received"
        # The order number identifies it. The Safepay tracker is a credential for
        # the payment page, so it is never put in an e-mail.
        body = (f"Safepay has confirmed your payment for order #{order.id}. Your order is next in line to be "
                f"confirmed, and we will email you when it is.")
    elif order.payment_status == "paid":
        headline = "payment received"
        body = ("We have matched your NayaPay payment. Your order is next in line "
                "to be confirmed, and we will email you when it is.")
    else:
        headline = "payment could not be verified"
        body = (f"We could not find a NayaPay payment matching transaction ID "
                f"{order.payment_reference}. Please reply to this email with the "
                f"correct transaction ID or a screenshot of your receipt.")

    settings = get_settings()
    try:
        msg = EmailMessage()
        msg["Subject"] = f"Order #{order.id}: {headline} — RoomFit"
        msg["From"] = formataddr((settings.MAIL_FROM_NAME, settings.MAIL_FROM))
        msg["To"] = _recipient(order)
        msg.set_content(
            f"Hi {order.customer_name},\n\n{body}\n\n"
            f"Order number: #{order.id}\nTotal: {_money(order.total_amount)}\n\n"
            f"— RoomFit\n"
        )
        _deliver(msg)
        logger.info("Order #%s: payment notice (%s) emailed to %s",
                    order.id, order.payment_status, _masked(order.customer_email))
        return True
    except Exception as exc:
        logger.warning("Order #%s: payment email failed (non-fatal): %s", order.id, exc)
        return False
