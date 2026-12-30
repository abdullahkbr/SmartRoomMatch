"""Diagram 10 - data flow diagram, level 1.

Evidence: processes follow the routers and services: admin (api/admin.py), products and
reviews (api/products.py, api/reviews.py), upload and analysis (api/upload.py,
services/image_processor.py), recommendation (services/recommendation_service.py,
api/layout.py), 3D room (api/room3d.py, services/room_3d_service.py), orders and payment
(api/orders.py, api/payments.py, api/coupons.py), tracking and receipt (api/orders.py).
Data stores are the tables of db/models.py plus the scan files and the CLIP cache file.
A store with the same identifier is drawn next to every process that uses it, so that
no flow has to cross another (Gane-Sarson convention for repeated stores).
"""
from dl import Canvas, gs_process, gs_store, entity

SLOT, SH, GAP = 22, 18, 14
rows = [  # key, number, name, stores (id, label, mode, flow label), extra slots
    ("P7", "7.0", "Administer store", [("D7", "Orders", "rw", "orders"), ("D2", "Reviews, feedback, events", "rw", "reviews"),
                                       ("D1", "Products", "rw", "products, stock")], 0),
    ("P1", "1.0", "Browse catalogue and reviews", [("D2", "Reviews, feedback, events", "rw", "reviews, events"),
                                                  ("D1", "Products", "r", "products")], 0),
    ("P2", "2.0", "Analyse room photograph", [("D3", "Scan files", "w", "scan files")], 0),
    ("P3", "3.0", "Recommend furniture and check fit", [("D1", "Products", "r", "products"), ("D4", "CLIP embedding cache", "r", "embeddings"),
                                                       ("D2", "Reviews, feedback, events", "rw", "votes")], 0),
    ("P4", "4.0", "Arrange room in 3D", [("D3", "Scan files", "r", "scan files"), ("D1", "Products", "r", "products"),
                                        ("D5", "Room layouts", "rw", "layouts")], 0),
    ("P5", "5.0", "Place order and pay", [("D1", "Products", "rw", "stock"), ("D6", "Coupons", "r", "coupon"),
                                         ("D7", "Orders", "w", "order record")], 3),
    ("P6", "6.0", "Track order and issue receipt", [("D7", "Orders", "r", "order record")], 0),
]
heights = []
for k, n, name, stores, extra in rows:
    slots = len(stores) + extra
    heights.append(max(44, slots * SLOT + 4))
total = sum(heights) + GAP * (len(rows) - 1) + 44
c = Canvas("10_dfd_level_1", total / 72.0)

PX, PW = 118, 96
PR = PX + PW
SX, SW = 270, 106
y = 12
top, proc = {}, {}
for (k, n, name, stores, extra), h in zip(rows, heights):
    top[k] = y
    proc[k] = gs_process(c, PX, y, PW, h, n, name, fs=6.8)
    for i, (sid, lab, mode, flab) in enumerate(stores):
        sy = y + 4 + i * SLOT
        gs_store(c, SX, sy, SW, SH, sid, lab, fs=6.2)
        ly = sy + SH / 2
        pts = [(PR, ly), (SX, ly)]
        if mode == "r":
            c.line([pts[1], pts[0]], end="open")
        elif mode == "w":
            c.line(pts, end="open")
        else:
            c.line(pts, end="open", start="open")
        c.text((PR + SX) / 2, ly - 7, flab, 6.0, bg=True, tag=f"{k}-{sid}-{flab}")
    y += h + GAP

# entities
cust = entity(c, 4, top["P1"], 44, top["P6"] + heights[-1] - top["P1"], "")
c.text(26, (top["P1"] + top["P6"] + heights[-1]) / 2, "Customer", 8, bold=True, rot=90)
adm = entity(c, 4, top["P7"], 44, heights[0], "Admin- istrator", 6.8)
p5y = top["P5"] + 3 * SLOT + 4
sp = entity(c, 400, p5y + 2, 47, 40, "Safepay", 6.8)
ml = entity(c, 400, p5y + 44, 47, 18, "E-mail server", 6.0)

def lab(x, yy, s, w=60, fs=6.2, tag=None):
    c.text(x, yy, c.wrap(s, w, fs), fs, bg=True, tag=tag or s[:20])

cin = {"P1": "search, filter, review text", "P2": "room photo, details", "P3": "votes, filters",
       "P4": "room size, corners, edits", "P5": "cart, delivery, coupon, payment method", "P6": "order number, phone"}
cout = {"P1": "catalogue, details, reviews", "P2": "room analysis, progress", "P3": "recommended furniture",
        "P4": "3D room, arrangement", "P5": "order confirmation", "P6": "status, receipt"}
for k in cin:
    h = heights[[r[0] for r in rows].index(k)]
    y1, y2 = top[k] + 15, top[k] + h - 12
    c.line([(48, y1), (PX, y1)], end="open")
    lab(83, y1 - 11, cin[k], 62, tag="in" + k)
    c.line([(PX, y2), (48, y2)], end="open")
    lab(83, y2 + 11, cout[k], 62, tag="out" + k)
c.line([(48, top["P7"] + 15), (PX, top["P7"] + 15)], end="open")
lab(83, top["P7"] + 4, "login, changes", 62, tag="admin-in")
c.line([(PX, top["P7"] + heights[0] - 12), (48, top["P7"] + heights[0] - 12)], end="open")
lab(83, top["P7"] + heights[0] + 2, "orders, statistics", 62, tag="admin-out")
# process to process
xm = PX + PW / 2
c.line([(xm, top["P2"] + heights[2]), (xm, top["P3"])], end="open")
lab(xm + 52, top["P2"] + heights[2] + GAP / 2, "room regions, free space", 100, tag="p2p3")
# Safepay and e-mail
y0 = top["P5"] + 3 * SLOT + 4
c.line([(PR, y0 + 10), (400, y0 + 10)], end="open")
lab(300, y0 + 19, "payment request", 70, tag="req")
c.line([(400, y0 + 28), (PR, y0 + 28)], end="open")
lab(300, y0 + 37, "signed payment result", 90, tag="res")
c.line([(PR, y0 + 52), (400, y0 + 52)], end="open")
lab(300, y0 + 61, "order and status e-mails", 90, tag="mail")
c.text(8, c.H - 9, "A data store with the same identifier is drawn once beside each process that uses it, so that no flow crosses another.",
       6.2, ha="left", tag="note")
c.save()
