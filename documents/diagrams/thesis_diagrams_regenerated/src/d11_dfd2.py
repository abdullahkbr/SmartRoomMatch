"""Diagram 11 - data flow diagram, level 2: decomposition of process 3.0 (recommend furniture and check fit).

Evidence: services/recommendation_service.py (RecommendationService.recommend: room embedding,
blend of style, colour, lighting and space scores with crowd feedback, hard filters, stock and
hidden checks, colour and lighting gate, diversity, fallback to live products) and
services/layout_service.py and services/image_processor.py (per-space fit check).
"""
from dl import Canvas, gs_process, gs_store, entity

c = Canvas("11_dfd_level_2", 5.9)
PX, PW, PH = 146, 128, 56
Y = [22, 102, 182, 262, 342]
names = [("3.1", "Embed room photograph (CLIP)"), ("3.2", "Score products against the room"),
         ("3.3", "Apply filters and availability"), ("3.4", "Check fit in free space"),
         ("3.5", "Assemble recommendation list")]
for (n, t), y in zip(names, Y):
    gs_process(c, PX, y, PW, PH, n, t, fs=6.8)

def lab(x, y, s, w=70, fs=6.2, tag=None):
    c.text(x, y, c.wrap(s, w, fs), fs, bg=True, tag=tag or s[:20])

# left side
c.box(6, Y[0], 78, Y[1] + PH - Y[0], "", lw=1.2)
c.text(45, (Y[0] + Y[1] + PH) / 2, c.wrap("2.0 Analyse room photograph", 70, 7), 7, bold=True)
cA = entity(c, 6, Y[2] + 2, 78, PH - 4, "Customer", 7.5)
c.box(6, Y[3], 78, PH, "", lw=1.2)
c.text(45, Y[3] + PH / 2, c.wrap("2.0 Analyse room photograph", 70, 7), 7, bold=True)
cB = entity(c, 6, Y[4] + 2, 78, PH - 4, "Customer", 7.5)
c.line([(84, Y[0] + 18), (PX, Y[0] + 18)], end="open")
lab(115, Y[0] + 7, "room photograph", 56, tag="a1")
c.line([(84, Y[1] + 24), (PX, Y[1] + 24)], end="open")
lab(115, Y[1] + 12, "room style, free-floor size", 56, tag="a2")
c.line([(84, Y[2] + 28), (PX, Y[2] + 28)], end="open")
lab(115, Y[2] + 12, "type, budget, colour, room size", 56, tag="a3")
c.line([(84, Y[3] + 28), (PX, Y[3] + 28)], end="open")
lab(115, Y[3] + 12, "free space, empty spaces", 56, tag="a4")
c.line([(PX, Y[4] + 28), (84, Y[4] + 28)], end="open")
lab(115, Y[4] + 12, "recommended furniture, fit results", 58, tag="a5")

# chain
xm = PX + PW / 2
for i, t in enumerate(["room embedding", "scored products", "eligible products", "fit-checked products"]):
    c.line([(xm, Y[i] + PH), (xm, Y[i + 1])], end="open")
    lab(xm + 46, Y[i] + PH + 12, t, 86, tag="chain" + str(i))

# stores
SX, SW, SH = 322, 120, 20
d4 = gs_store(c, SX, Y[1] + 6, SW, SH, "D4", "CLIP embedding cache", fs=6.3)
d2 = gs_store(c, SX, Y[1] + 30, SW, SH, "D2", "Reviews, feedback, events", fs=6.3)
d1a = gs_store(c, SX, Y[2] + 18, SW, SH, "D1", "Products", fs=6.3)
d1b = gs_store(c, SX, Y[4] + 18, SW, SH, "D1", "Products", fs=6.3)
PR = PX + PW
for st, mode, text, yoff in ((d4, "r", "catalogue embeddings", 0), (d2, "r", "recommendation votes", 0)):
    y = st.cy
    c.line([(SX, y), (PR, y)], end="open")
    lab(298, y - 8, text, 50, tag="s" + text[:6])
c.line([(SX, d1a.cy), (PR, d1a.cy)], end="open")
lab(298, d1a.cy - 8, "stock, hidden, price, colour", 50, tag="s3")
c.line([(SX, d1b.cy), (PR, d1b.cy)], end="open")
lab(298, d1b.cy - 8, "live products (fallback)", 50, tag="s5")
c.text(6, c.H - 8, "Process 2.0 and the Customer appear twice so that no flow crosses another; D1 is the same data store as in Level 1.",
       6.2, ha="left", tag="note")
c.save()
