"""Diagram 1 - use case diagram.

Evidence (backend/app/api and frontend/pages): guest checkout only, so there is no customer
sign-up or log-in; the administrator signs in with a password-derived token (admin.py).
Includes/extends only where the code supports them:
  Upload Room Photo <<include>> Validate Photo (ImageValidator) and Analyse Room Photo
  (ImageProcessor); Get Furniture Recommendations <<include>> Analyse Room Photo;
  Apply Discount Code and Pay Online with Safepay <<extend>> Place Order (optional steps,
  Cash on Delivery is the base flow); Place Order <<include>> Send Order E-mail (orders.py);
  every administrator use case <<include>> Authenticate Administrator (admin.py dependency).
"""
from dl import Canvas, ell_pt

c = Canvas("01_use_case_diagram", 8.3)
UW, UH = 140, 23
XA, XB = 164, 330           # centres of the two use-case columns
BW = 124

groups = [
    ("Catalogue", ["Browse and Search Furniture", "Filter Products", "View Product Details",
                   "Submit Product Review", "Manage Favourites"]),
    ("Room scanner", ["Upload Room Photo", "Get Furniture Recommendations", "Rate a Recommendation",
                      "View Room in 3D and Arrange Furniture"]),
    ("Ordering", ["Manage Shopping Cart", "Place Order", "Track Order", "View Receipt"]),
    ("Administration", ["Manage Products and Stock", "Manage Orders and Payments", "Moderate Reviews",
                        "View Sales Analytics"]),
]
y = 34
UC = {}
frames = []
for gname, items in groups:
    top = y - 8
    y += 16
    for it in items:
        UC[it] = c.ellipse(XA, y, UW, UH, it, 6.9)
        y += 28.5
    frames.append((gname, top, y - 28.5 + UH / 2 + 6))
    y += 4
H = y
for gname, t, b in frames:
    c.box(82, t, 160, b - t, "", fc="none", lw=0.6, dashed=True, z=0)
    c.text(88, t + 7, gname, 6.6, ha="left", italic=True, bold=True)
c.box(72, 6, 336, H - 2, "", fc="none", lw=1.2, z=0)
c.text(80, 17, "RoomFit web application", 8, ha="left", bold=True)

# --- second column ---
up, ge = UC["Upload Room Photo"], UC["Get Furniture Recommendations"]
val = c.ellipse(XB, up.cy - 13, BW, UH, "Validate Photo", 6.9)
ana = c.ellipse(XB, up.cy + 15, BW, UH, "Analyse Room Photo", 6.9)
po = UC["Place Order"]
disc = c.ellipse(XB, po.cy - 29, BW, UH, "Apply Discount Code", 6.9)
saf = c.ellipse(XB, po.cy, BW, UH, "Pay Online with Safepay", 6.9)
mail = c.ellipse(XB, po.cy + 29, BW, UH, "Send Order E-mail", 6.9)
mp = UC["Manage Products and Stock"]
auth = c.ellipse(XB, (UC["Manage Orders and Payments"].cy + UC["Moderate Reviews"].cy) / 2, BW, UH,
                 "Authenticate Administrator", 6.9)

def rel(a, b, kind, lab, bend=None):
    p0 = ell_pt(a, b.cx, b.cy)
    p1 = ell_pt(b, a.cx, a.cy)
    c.line([p0, p1], end="open", dashed=True)
    mx, my = (p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2
    c.text(mx, my - 5, f"«{kind}»", 6, italic=True, bg=True, tag=f"{kind}{a.cy:.0f}{b.cy:.0f}")

rel(up, val, "include", "")
rel(up, ana, "include", "")
rel(ge, ana, "include", "")
rel(disc, po, "extend", "")
rel(saf, po, "extend", "")
rel(po, mail, "include", "")
for k in ("Manage Products and Stock", "Manage Orders and Payments", "Moderate Reviews", "View Sales Analytics"):
    rel(UC[k], auth, "include", "")

# --- actors ---
cust_ys = [UC[k].cy for k in sum([g[1] for g in groups[:3]], [])]
cy = (cust_ys[0] + cust_ys[-1]) / 2
c.actor(34, cy - 30, "Customer", 7.5)
for k in sum([g[1] for g in groups[:3]], []):
    c.line([(36, cy - 2), (UC[k].l, UC[k].cy)])
adm_ys = [UC[k].cy for k in groups[3][1]]
ay = (adm_ys[0] + adm_ys[-1]) / 2
c.actor(34, ay - 30, "Administrator", 7.5)
for k in groups[3][1]:
    c.line([(36, ay - 2), (UC[k].l, UC[k].cy)])
c.actor(430, saf.cy - 28, "Safepay\ngateway", 7)
c.line([(saf.r, saf.cy), (420, saf.cy)])
c.actor(430, mail.cy + 8, "E-mail\nserver", 7)
c.line([ell_pt(mail, 420, mail.cy + 30), (420, mail.cy + 30)])
c.save()
