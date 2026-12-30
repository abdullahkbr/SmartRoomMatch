"""Diagram 4 - activity diagram: from the room photograph to a placed order.

Evidence: scannerPage.js (browser-side photo check, progress identifier, failure message),
api/upload.py and services/image_processor.py (validation, ArUco/YOLO detection, scene parse,
room analysis, free space, recommendation, empty-result reasons), recommendation_service.py
(filters, stock check), api/coupons.py and api/orders.py (coupon, stock check and deduction,
order, e-mail), api/payments.py (Safepay start, signed result), checkoutPage.js (payment
choice: Cash on Delivery or Safepay), receipt page (api/orders.py receipt).
"""
from dl import Canvas

PITCH = 25.5
ROWS = 22
c = Canvas("04_activity_diagram", (46 + PITCH * ROWS) / 72.0)
LX, RX = 112, 338
W_L, W_R = 184, 196
def Y(r): return 52 + r * PITCH

c.box(2, 2, 447, c.H - 4, "", lw=1.1, fc="none", z=0)
c.ax.plot([225, 225], [2, c.H - 2], color="black", lw=0.8, zorder=0)
c.ax.plot([2, 449], [26, 26], color="black", lw=0.8, zorder=0)
c.text(112, 14, "Customer", 8, bold=True)
c.text(338, 14, "RoomFit system", 8, bold=True)

nodes = {}
def act(key, lane, r, text, h=19):
    x = LX if lane == "L" else RX
    w = W_L if lane == "L" else W_R
    nodes[key] = c.box(x - w / 2, Y(r) - h / 2, w, h, text, 6.3, rounded=6, pad=3)
    return nodes[key]
def dec(key, lane, r, text):
    x = LX if lane == "L" else RX
    nodes[key] = c.diamond(x, Y(r), 142, 22, text, 6.0)
    return nodes[key]

start = c.circle(LX, Y(0) - 2, 5, filled=True)
act("a1", "L", 1, "Open the scanner; choose a photo, room type, budget and options")
act("a2", "R", 2, "Check the photograph in the browser")
dec("d1", "R", 3, "Photo readable?")
act("m1", "L", 3, "Show a message")
act("a4", "R", 4, "Upload the photo with a progress identifier")
dec("d2", "R", 5, "Accepted by the server?")
act("m2", "L", 5, "Show the rejection reason")
act("a6", "R", 6, "Detect ArUco markers and existing furniture (YOLOv8)")
act("a7", "R", 7, "Parse the scene (SegFormer): floor, walls, windows, doors, furniture", h=21)
act("a8", "R", 8, "Measure free floor and camera pose; flag an estimated floor", h=21)
act("a9", "R", 9, "Rank products with CLIP; apply filters and fit checks")
dec("d3", "R", 10, "Any product fits and is in stock?")
act("m3", "L", 10, "Read the reason; change the choices")
act("a11", "R", 11, "Return empty spaces and recommended furniture")
act("a12", "L", 12, "Review results; optionally arrange furniture in the 3D room", h=21)
act("a13", "L", 13, "Add products to the cart; start checkout")
act("a14", "L", 14, "Enter name, e-mail, phone and delivery address")
dec("d4", "L", 15, "Discount code?")
act("a15", "R", 15, "Validate the code; recalculate the total")
act("a16", "L", 16, "Choose Cash on Delivery or Safepay")
act("a17", "R", 17, "Place order: check and deduct stock, save, send e-mail", h=21)
dec("d5", "R", 18, "Safepay selected?")
act("a18", "L", 18, "Pay on the Safepay page")
act("a19", "R", 19, "Verify the signed result; mark the order paid")
act("a20", "R", 20, "Show the order confirmation and receipt")
endc = c.circle(RX, Y(21) + 2, 6, ring=True)

def bot(n): return n.side("b", 0.5)
def top(n): return n.side("t", 0.5)
def vert(a, b, label=None):
    c.line([bot(a), top(b)], end="open")
def elbow_lr(a, b):           # leave a's side, travel horizontally to b's column, drop to b
    if a.cx < b.cx:
        p0 = a.side("r", 0.5)
    else:
        p0 = a.side("l", 0.5)
    c.line([p0, (b.cx, p0[1]), top(b)], end="open")
n = nodes
c.line([(LX, Y(0) + 3), top(n["a1"])], end="open")
elbow_lr(n["a1"], n["a2"])
vert(n["a2"], n["d1"])
# decision d1: no -> m1 (loop back to a1); yes -> a4
c.line([n["d1"].side("l", 0.5), n["m1"].side("r", 0.5)], end="open")
c.text(250, Y(3) - 6, "no", 6.3, bg=True, tag="no1")
vert(n["d1"], n["a4"]); c.text(347, Y(3) + 16, "yes", 6.3, bg=True, tag="yes1")
vert(n["a4"], n["d2"])
c.line([n["d2"].side("l", 0.5), n["m2"].side("r", 0.5)], end="open")
c.text(250, Y(5) - 6, "no", 6.3, bg=True, tag="no2")
vert(n["d2"], n["a6"]); c.text(347, Y(5) + 16, "yes", 6.3, bg=True, tag="yes2")
vert(n["a6"], n["a7"]); vert(n["a7"], n["a8"]); vert(n["a8"], n["a9"]); vert(n["a9"], n["d3"])
c.line([n["d3"].side("l", 0.5), n["m3"].side("r", 0.5)], end="open")
c.text(250, Y(10) - 6, "no", 6.3, bg=True, tag="no3")
vert(n["d3"], n["a11"]); c.text(347, Y(10) + 16, "yes", 6.3, bg=True, tag="yes3")
elbow_lr(n["a11"], n["a12"])
vert(n["a12"], n["a13"]); vert(n["a13"], n["a14"]); vert(n["a14"], n["d4"])
# loops back to the first action (left margin)
for k in ("m1", "m2", "m3"):
    p = n[k].side("l", 0.5)
    c.line([p, (10, p[1]), (10, n["a1"].cy), n["a1"].side("l", 0.5)], end="open")
# discount decision: yes -> a15 -> a16 ; no -> a16
c.line([n["d4"].side("r", 0.5), n["a15"].side("l", 0.5)], end="open")
c.text(236, Y(15) - 6, "yes", 6.3, bg=True, tag="yes4")
c.line([n["a15"].side("b", 0.15), (n["a15"].x + 0.15 * n["a15"].w, Y(16)), n["a16"].side("r", 0.5)], end="open")
c.line([bot(n["d4"]), top(n["a16"])], end="open")
c.text(124, Y(15) + 16, "no", 6.3, bg=True, tag="no4")
elbow_lr(n["a16"], n["a17"])
vert(n["a17"], n["d5"])
c.line([n["d5"].side("l", 0.5), n["a18"].side("r", 0.5)], end="open")
c.text(250, Y(18) - 6, "yes", 6.3, bg=True, tag="yes5")
c.line([n["a18"].side("b", 0.5), (n["a18"].cx, Y(19)), n["a19"].side("l", 0.5)], end="open")
vert(n["d5"], n["a19"]); c.text(347, Y(18) + 14, "", 6.3, tag="x")
c.line([n["d5"].side("r", 0.5), (446, Y(18)), (446, Y(20)), n["a20"].side("r", 0.5)], end="open")
c.text(436, Y(18) - 6, "no (COD)", 6.0, ha="right", bg=True, tag="no5")
vert(n["a19"], n["a20"])
c.line([bot(n["a20"]), (RX, Y(21) + 2 - 6)], end="open")
c.save()
