"""Diagram 9 - data flow diagram, level 0 (context).

Evidence: external actors and flows are those of the API routers (customer-facing routers,
api/admin.py), api/payments.py (Safepay) and services/mailer.py (SMTP).
"""
from dl import Canvas, gs_process

c = Canvas("09_dfd_level_0", 4.9)
H = c.H
top, bot = 12, H - 12

P = gs_process(c, 176, top, 100, bot - top, "0", "RoomFit web application")
cust = c.box(4, top, 58, bot - top, "", lw=1.2)
c.text(33, (top + bot) / 2, "Customer", 8, bold=True, inside=cust)
adm = c.box(390, top, 57, 78, "Administrator", 7.5, bold=True, lw=1.2)
sp = c.box(390, top + 104, 57, 70, "Safepay payment gateway", 7.2, bold=True, lw=1.2)
ml = c.box(390, top + 200, 57, 60, "E-mail (SMTP) server", 7.2, bold=True, lw=1.2)

def flow(a, b, ya, yb, label, lx=None, w=96, up=True):
    c.line([(a, ya), (b, yb)], end="open")
    mx = (a + b) / 2
    t = c.wrap(label, w, 6.5)
    c.text(mx, ya - 11 if up else ya + 11, t, 6.5, bg=True, tag=label[:20])

# customer -> system
ys = [top + 28, top + 78, top + 128]
flow(62, 176, ys[0], ys[0], "search, filter, room photo and room details", w=100)
flow(62, 176, ys[1], ys[1], "cart, delivery details, coupon, payment method", w=100)
flow(62, 176, ys[2], ys[2], "reviews, votes, order number and phone", w=100)
# system -> customer
ys2 = [top + 178, top + 228, top + 278]
flow(176, 62, ys2[0], ys2[0], "catalogue and product details", w=100)
flow(176, 62, ys2[1], ys2[1], "room analysis, recommended furniture, 3D room", w=100)
flow(176, 62, ys2[2], ys2[2], "order confirmation, receipt, order status", w=100)
# admin
flow(390, 276, top + 20, top + 20, "login, product, stock, order and review changes", w=100)
flow(276, 390, top + 62, top + 62, "orders, statistics, analytics", w=100, up=False)
# safepay
flow(276, 390, top + 120, top + 120, "payment request for order total", w=100)
flow(390, 276, top + 160, top + 160, "signed payment result", w=100, up=False)
# mail
flow(276, 390, top + 230, top + 230, "order and status e-mails", w=100)
c.save()
