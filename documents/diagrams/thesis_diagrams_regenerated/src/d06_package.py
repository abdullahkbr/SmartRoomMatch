"""Diagram 6 - package diagram (backend packages and frontend modules).

Dependencies are the direct import statements found by parsing the source:
backend with ast over backend/app/**/*.py, frontend with a regular expression over
frontend/assets/js/**/*.js (see verify_against_source.py).
Backend: api -> security, services, config, db, data, core; services -> api, cv, config, db, data, core;
security -> config, db; db -> config, data.
Frontend: pages/*.html -> js/pages; js/pages -> js/components, js/api, js/utils, config.js;
js/components -> js/api, js/utils, config.js; js/api -> js/utils, config.js; js/utils -> config.js."""
from dl import Canvas

c = Canvas("06_package_diagram", 8.3)

def package(x, y, w, h, name, sub="", top=False):
    tab_w = min(46, w * 0.55)
    c.box(x, y - 10, tab_w, 10, "", lw=0.9)
    sh = c.box(x, y, w, h, "", lw=0.9)
    if top:      # tall package: label at the top
        c.text(x + w / 2, y + 12, name, 8, bold=True, inside=sh)
        c.text(x + w / 2, y + 23, sub, 6.3, inside=sh)
    else:
        c.text(x + w / 2, y + h / 2 - (5 if sub else 0), name, 8, bold=True, inside=sh)
        if sub:
            c.text(x + w / 2, y + h / 2 + 7, sub, 6.3, inside=sh)
    return sh

def arrow(pts):
    c.line(pts, end="open", dashed=True, lw=0.8)

# ---------------- backend ----------------
c.text(8, 10, "(a) Backend: Python package app", 8.2, ha="left", bold=True)
SX, SW = 150, 100
y0, bh, gp = 72, 32, 14
names = [("core", "app.core"), ("data", "app.data"), ("db", "app.db"), ("config", "app.config"), ("security", "app.security")]
stack = {}
for i, (n, s) in enumerate(names):
    stack[n] = package(SX, y0 + i * (bh + gp), SW, bh, n, s)
bottom = stack["security"].b
api = package(8, 30, 84, bottom + 10 - 30, "api", "app.api (routers)", top=True)
svc = package(306, 30, 64, bottom + 10 - 30, "services", "app.services", top=True)
cv = package(386, 30, 60, 40, "cv", "app.cv")
# api <-> services (above the stack)
arrow([(api.r, 44), (svc.l, 44)])
arrow([(svc.l, 56), (api.r, 56)])
# services -> cv
arrow([(svc.r, cv.cy), (cv.l, cv.cy)])
# api -> all five stack packages; services -> four
for n, sh in stack.items():
    yy = sh.cy - (6 if n == "security" else 0)
    arrow([(api.r, yy), (sh.l, yy)])
    if n != "security":
        arrow([(svc.l, sh.cy), (sh.r, sh.cy)])
# db -> data, db -> config (adjacent); security -> config (adjacent)
arrow([(stack["db"].cx + 8, stack["db"].t), (stack["db"].cx + 8, stack["data"].b)])
arrow([(stack["db"].cx + 8, stack["db"].b), (stack["db"].cx + 8, stack["config"].t)])
arrow([(stack["security"].cx + 8, stack["security"].t), (stack["security"].cx + 8, stack["config"].b)])
# security -> db: left lane around the config package
lx = SX - 14
ys = stack["security"].cy + 7
yd = stack["db"].cy + 7
arrow([(stack["security"].l, ys), (lx, ys), (lx, yd), (stack["db"].l, yd)])

# ---------------- frontend ----------------
oy = 330
c.text(8, oy, "(b) Frontend: static HTML pages and JavaScript modules", 8.2, ha="left", bold=True)
FX, FW, fh, fg = 165, 120, 28, 14
fnames = [("pages/*.html", "HTML documents"), ("js/pages", "page controllers"), ("js/components", "UI components"),
          ("js/api", "HTTP client"), ("js/utils", "pure logic"), ("config.js", "API base address")]
F = [package(FX, oy + 26 + i * (fh + fg), FW, fh, n, s) for i, (n, s) in enumerate(fnames)]
html, jp, comp, api2, util, cfg2 = F
for a, b in ((html, jp), (jp, comp), (comp, api2), (api2, util), (util, cfg2)):
    arrow([(a.cx + 12, a.b), (b.cx + 12, b.t)])
R1, R2 = FX + FW + 16, FX + FW + 30
L1, L2, L3 = FX - 16, FX - 30, FX - 44
# right side
arrow([(jp.r, jp.cy + 4), (R1, jp.cy + 4), (R1, api2.cy - 4), (api2.r, api2.cy - 4)])        # jp -> api
arrow([(api2.r, api2.cy + 4), (R1, api2.cy + 4), (R1, cfg2.cy - 4), (cfg2.r, cfg2.cy - 4)])   # api -> cfg
arrow([(jp.r, jp.cy - 4), (R2, jp.cy - 4), (R2, util.cy), (util.r, util.cy)])                 # jp -> utils
# left side
arrow([(comp.l, comp.cy + 4), (L1, comp.cy + 4), (L1, util.cy), (util.l, util.cy)])           # comp -> utils
arrow([(comp.l, comp.cy - 4), (L2, comp.cy - 4), (L2, cfg2.cy - 4), (cfg2.l, cfg2.cy - 4)])   # comp -> cfg
arrow([(jp.l, jp.cy), (L3, jp.cy), (L3, cfg2.cy + 4), (cfg2.l, cfg2.cy + 4)])                # jp -> cfg
c.save()
print("end", F[-1].b)
