"""Entity-relationship diagram of the implemented PostgreSQL schema (17 Oct 2026).

Source: backend/app/db/models.py (columns, types, nullability, indexes,
defaults). The models declare NO ForeignKey constraints and no junction
tables; the model docstrings state why (history must survive a product
being removed). Columns that refer to products.id by meaning are drawn as
dashed "logical references" and labelled as not enforced.
Run: python database_erd_final.py
"""
from pathlib import Path
from dg import Diagram, MONO

OUT = Path(__file__).resolve().parent / "database_erd_final.svg"
W = 1960
d = Diagram(W, 1120, "RoomFit — Entity-Relationship Diagram (PostgreSQL, as implemented)")
ROW = 21


def table(x, y, w, name, cols):
    """cols: (key, name, type, constraints). Returns (box, {col: y_center})."""
    h = 34 + len(cols) * ROW + 8
    d.rect(x, y, w, h, fill="#fff", stroke="#333", rx=4)
    d.rect(x, y, w, 34, fill="#DCE6F0", stroke="#333", rx=4)
    d.text(x + w / 2, y + 23, name, size=16, weight="bold", anchor="middle")
    ys = {}
    for i, (key, col, typ, cons) in enumerate(cols):
        cy = y + 34 + 4 + i * ROW + 15
        ys[col] = cy - 5
        if i:
            d.line([(x + 1, cy - 15), (x + w - 1, cy - 15)], sw=0.5, color="#ccc")
        d.text(x + 10, cy, key, size=11.5, weight="bold", font=MONO, fill="#8B1A1A")
        d.text(x + 46, cy, col, size=12, font=MONO, weight="bold" if key else "normal")
        d.text(x + w * 0.47, cy, typ, size=11.5, font=MONO, fill="#333")
        d.text(x + w - 10, cy, cons, size=11, anchor="end", fill="#555")
    return (x, y, w, h), ys


products = [("PK", "id", "INTEGER", "auto"), ("", "name", "VARCHAR(200)", "NOT NULL"),
            ("", "category", "VARCHAR(100)", "NOT NULL, idx"), ("", "subcategory", "VARCHAR(100)", "NOT NULL, idx"),
            ("", "price", "FLOAT", "NOT NULL"), ("", "tags", "VARCHAR[]", "NOT NULL"),
            ("", "image_url", "TEXT", "NOT NULL"), ("", "width_cm", "FLOAT", "null"), ("", "depth_cm", "FLOAT", "null"),
            ("", "height_cm", "FLOAT", "null"), ("", "dims_source", "VARCHAR(20)", "null"), ("", "model_url", "TEXT", "null"),
            ("", "color", "VARCHAR(30)", "null, idx"), ("", "color_hex", "VARCHAR(7)", "null"),
            ("", "material", "VARCHAR(40)", "null"), ("", "style", "VARCHAR(40)", "null"),
            ("", "source", "VARCHAR(60)", "null"), ("", "license", "VARCHAR(30)", "null"),
            ("", "stock", "INTEGER", "NOT NULL, default 0"), ("", "is_hidden", "BOOLEAN", "NOT NULL, default false"),
            ("", "created_at", "TIMESTAMPTZ", "null")]
orders = [("PK", "id", "INTEGER", "auto"), ("", "customer_name", "VARCHAR(200)", "NOT NULL"),
          ("", "customer_email", "VARCHAR(200)", "NOT NULL"), ("", "customer_phone", "VARCHAR(50)", "NOT NULL"),
          ("", "payment_method", "VARCHAR(50)", "NOT NULL"), ("", "payment_status", "VARCHAR(20)", "NOT NULL, def 'unpaid'"),
          ("", "payment_reference", "VARCHAR(60)", "null, idx"), ("", "shipping_address", "TEXT", "null"),
          ("", "items", "JSONB", "NOT NULL"), ("", "total_amount", "FLOAT", "NOT NULL"),
          ("", "status", "VARCHAR(30)", "NOT NULL, def 'pending'"), ("", "created_at", "TIMESTAMPTZ", "null")]
layouts = [("PK", "id", "INTEGER", "auto"), ("UQ", "upload_id", "VARCHAR(40)", "NOT NULL, unique"),
           ("", "layout", "JSONB", "NOT NULL"), ("", "updated_at", "TIMESTAMPTZ", "null, idx")]
reviews = [("PK", "id", "INTEGER", "auto"), ("", "product_id", "INTEGER", "NOT NULL, idx"),
           ("", "author", "VARCHAR(60)", "NOT NULL"), ("", "rating", "SMALLINT", "NOT NULL"),
           ("", "comment", "TEXT", "NOT NULL"), ("", "client", "VARCHAR(64)", "null, idx"),
           ("", "is_hidden", "BOOLEAN", "NOT NULL"), ("", "created_at", "TIMESTAMPTZ", "null, idx")]
feedback = [("PK", "id", "INTEGER", "auto"), ("", "upload_id", "VARCHAR(40)", "NOT NULL, idx"),
            ("", "product_id", "INTEGER", "NOT NULL, idx"), ("", "vote", "SMALLINT", "NOT NULL"),
            ("", "room_embedding", "BYTEA", "null"), ("", "created_at", "TIMESTAMPTZ", "null, idx")]
events = [("PK", "id", "INTEGER", "auto"), ("", "kind", "VARCHAR(20)", "NOT NULL, idx"),
          ("", "product_id", "INTEGER", "null, idx"), ("", "query", "VARCHAR(120)", "null"),
          ("", "referrer", "VARCHAR(120)", "null, idx"), ("", "path", "VARCHAR(200)", "null"),
          ("", "created_at", "TIMESTAMPTZ", "null, idx")]

(ob, _) = table(40, 90, 520, "orders", orders)
(lb, _) = table(40, ob[1] + ob[3] + 60, 520, "room_layouts", layouts)
(pb, pys) = table(700, 90, 540, "products", products)
(rb, rys) = table(1400, 90, 520, "reviews", reviews)
(fb, fys) = table(1400, rb[1] + rb[3] + 50, 520, "feedback", feedback)
(eb, eys) = table(1400, fb[1] + fb[3] + 50, 520, "events", events)

# Logical references product_id -> products.id: each enters products' right
# edge at its own height, so no two connectors share a segment.
px = pb[0] + pb[2]
BUS_X = 1320
for col_y in (rys["product_id"], fys["product_id"], eys["product_id"]):
    d.line([(1400, col_y), (BUS_X, col_y)], dash="7 5")
d.line([(BUS_X, eys["product_id"]), (BUS_X, pys["id"]), (px, pys["id"])], dash="7 5", end="open")
d.label(BUS_X - 6, pb[1] + pb[3] + 30, "product_id (reviews, feedback, events) → products.id", size=11.5, anchor="end")
d.label(BUS_X - 6, pb[1] + pb[3] + 50, "logical reference — no FK constraint (0..* to 1)", size=11.5, anchor="end")

# Notes
ny = max(lb[1] + lb[3], pb[1] + pb[3] + 60, eb[1] + eb[3]) + 40
notes = [
    "• Primary keys: every table has an auto-increment INTEGER id. No foreign keys, no junction tables are declared (backend/app/db/models.py).",
    "• Dashed lines = columns that refer to products.id by meaning only; the application checks them, the database does not (history survives product removal).",
    "• orders.items (JSONB) stores a snapshot list [{product_id, name, price, quantity}] taken when the order is placed — not a relational link.",
    "• feedback.upload_id and room_layouts.upload_id hold a scan id (32 hex chars); scans are files in backend/storage, not a table.",
    "• Cart is kept in the browser (localStorage), so there is no cart table; payment details live on the orders row (no payments table).",
]
for i, s in enumerate(notes):
    d.text(40, ny + i * 22, s, size=13, fill="#333")
d.text(W - 30, ny + len(notes) * 22 + 20, "Source: diagrams/final_src/database_erd_final.py", size=12, anchor="end", fill="#666")
d.h = ny + len(notes) * 22 + 40
d.save(OUT)
