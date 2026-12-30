"""Diagram 8 - entity relationship diagram of the RoomFit PostgreSQL schema (crow's foot notation).

Evidence: backend/app/db/models.py (SQLAlchemy models, compiled offline to PostgreSQL DDL
for the validation report). The schema declares NO foreign-key constraints: products,
orders, coupons, reviews, feedback, events and room_layouts are linked only by column
values, so every relationship is drawn dashed as a logical reference.
"""
from dl import Canvas

c = Canvas("08_entity_relationship_diagram", 5.25)
LH = 9.0

def table(x, y, w, name, cols):
    h = 16 + LH * len(cols) + 4
    c.box(x, y, w, 16, name, 8, bold=True)
    body = c.box(x, y + 16, w, h - 16, "", lw=0.9)
    for i, (col, key) in enumerate(cols):
        yy = y + 16 + 4 + LH * i + LH / 2 - 1
        c.text(x + 4, yy, col, 6.5, ha="left", bold=(key == "PK"))
        if key:
            c.text(x + w - 4, yy, key, 6.5, ha="right", italic=True)
    return type(body)(x, y, w, h)

products = table(188, 12, 118, "products", [
    ("id", "PK"), ("name", ""), ("category", ""), ("subcategory", ""), ("price", ""), ("tags", ""),
    ("image_url", ""), ("width_cm", ""), ("depth_cm", ""), ("height_cm", ""), ("dims_source", ""),
    ("model_url", ""), ("color", ""), ("color_hex", ""), ("material", ""), ("style", ""),
    ("source", ""), ("license", ""), ("stock", ""), ("is_hidden", ""), ("created_at", "")])
coupons = table(10, 12, 118, "coupons", [
    ("id", "PK"), ("code", "UQ"), ("discount_type", ""), ("value", ""), ("is_active", ""), ("created_at", "")])
orders = table(10, 120, 130, "orders", [
    ("id", "PK"), ("customer_name", ""), ("customer_email", ""), ("customer_phone", ""),
    ("payment_method", ""), ("payment_status", ""), ("payment_reference", ""), ("shipping_address", ""),
    ("items (JSONB)", ""), ("total_amount", ""), ("status", ""), ("created_at", ""),
    ("discount_code", "FK"), ("discount_amount", "")])
reviews = table(338, 12, 108, "reviews", [
    ("id", "PK"), ("product_id", "FK"), ("author", ""), ("rating", ""), ("comment", ""),
    ("client", ""), ("is_hidden", ""), ("created_at", "")])
events = table(338, 112, 108, "events", [
    ("id", "PK"), ("kind", ""), ("product_id", "FK"), ("query", ""), ("referrer", ""),
    ("path", ""), ("created_at", "")])
feedback = table(338, 203, 108, "feedback", [
    ("id", "PK"), ("upload_id", "FK"), ("product_id", "FK"), ("vote", ""),
    ("room_embedding", ""), ("created_at", "")])
layouts = table(338, 311, 108, "room_layouts", [
    ("id", "PK"), ("upload_id", "UQ"), ("layout (JSONB)", ""), ("updated_at", "")])


import math
def sym(P, d, kind):
    """Crow's foot symbol at point P on an entity edge; d = unit vector pointing away from the entity."""
    px, py = -d[1], d[0]
    def at(t): return (P[0] + d[0] * t, P[1] + d[1] * t)
    def bar(t, h=3.6):
        a = at(t)
        c.ax.plot([a[0] - px * h, a[0] + px * h], [a[1] - py * h, a[1] + py * h], color="black", lw=0.8, zorder=4)
    def ring(t, r=2.5):
        a = at(t)
        c.circle(a[0], a[1], r)
    if kind in ("many", "zero_many"):
        apex = at(9)
        for off in (-4.2, 0, 4.2):
            c.ax.plot([apex[0], P[0] + px * off], [apex[1], P[1] + py * off], color="black", lw=0.8, zorder=4)
        if kind == "zero_many":
            ring(12.5)
        else:
            bar(11.5)
    elif kind == "one":
        bar(5); bar(8.5)
    elif kind == "zero_one":
        bar(5); ring(9.5)

def rel(P, Q, kp, kq):
    c.line([P, Q], dashed=True)
    n = math.hypot(Q[0] - P[0], Q[1] - P[1])
    d = ((Q[0] - P[0]) / n, (Q[1] - P[1]) / n)
    sym(P, d, kp)
    sym(Q, (-d[0], -d[1]), kq)

# products 1 -- 0..N reviews / events / feedback  (product_id)
for tgt, yy in ((reviews, 40), (events, 150), (feedback, 213)):
    rel((products.r, yy), (tgt.l, yy), "one", "zero_many")
# orders N -- M products (order items hold product identifiers)
rel((orders.r, 175), (products.l, 175), "zero_many", "zero_many")
# coupons 0..1 -- 0..N orders (discount_code)
rel((coupons.cx + 20, coupons.b), (coupons.cx + 20, orders.t), "zero_one", "zero_many")
# room_layouts 0..1 -- 0..N feedback (upload_id)
rel((layouts.cx + 20, layouts.t), (layouts.cx + 20, feedback.b), "zero_one", "zero_many")
c.save()
