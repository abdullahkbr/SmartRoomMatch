"""Small drawing library for the thesis diagrams.

Every diagram is drawn on a canvas that is exactly the printed size (text width
6.27 in, so 1 unit = 1 pt = 1/72 in) and is placed in LaTeX at width=\\textwidth
without scaling, so a font size set here is the printed font size.

Style: white background, black text, black borders, black connectors.
Output: vector PDF (fonts embedded), 300 dpi PNG, plus a validation report line
for each diagram (text inside the canvas, text inside its shape, no text overlap).
"""
from __future__ import annotations

import math
import os
from dataclasses import dataclass, field

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402
from matplotlib.patches import Circle, Ellipse, Polygon, Rectangle  # noqa: E402

TEXT_WIDTH_IN = 6.27           # a4 width 8.27 in minus two 1 in margins
PT = 72.0
BLACK = "black"

_families = {f.name for f in font_manager.fontManager.ttflist}
FONT = next((f for f in ("Arial", "Liberation Sans", "DejaVu Sans") if f in _families), "DejaVu Sans")
matplotlib.rcParams.update({
    "pdf.fonttype": 42, "ps.fonttype": 42, "svg.fonttype": "path", "font.family": FONT,
    "axes.linewidth": 0.8, "savefig.facecolor": "white", "figure.facecolor": "white",
})

OUT_ROOT = os.path.dirname(os.path.abspath(__file__))


@dataclass
class Shape:
    x: float
    y: float
    w: float
    h: float

    @property
    def l(self): return self.x
    @property
    def r(self): return self.x + self.w
    @property
    def t(self): return self.y
    @property
    def b(self): return self.y + self.h
    @property
    def cx(self): return self.x + self.w / 2
    @property
    def cy(self): return self.y + self.h / 2

    def side(self, which, f=0.5):
        """Point on a side: 'l','r','t','b' at fraction f along it."""
        if which == "l": return (self.l, self.y + self.h * f)
        if which == "r": return (self.r, self.y + self.h * f)
        if which == "t": return (self.x + self.w * f, self.t)
        if which == "b": return (self.x + self.w * f, self.b)
        raise ValueError(which)


class Canvas:
    def __init__(self, name: str, height_in: float, width_in: float = TEXT_WIDTH_IN):
        self.name = name
        self.W = width_in * PT
        self.H = height_in * PT
        self.fig = plt.figure(figsize=(width_in, height_in), dpi=PT)
        self.ax = self.fig.add_axes([0, 0, 1, 1])
        self.ax.set_xlim(0, self.W)
        self.ax.set_ylim(self.H, 0)
        self.ax.axis("off")
        self.texts: list[tuple] = []     # (artist, container shape or None, tag)
        self.problems: list[str] = []
        self.shapes: list[Shape] = []

    # ---------- text ----------
    def text(self, x, y, s, fs=7.5, ha="center", va="center", bold=False, italic=False,
             inside: Shape | None = None, bg=False, rot=0, tag=""):
        t = self.ax.text(x, y, s, fontsize=fs, ha=ha, va=va, color=BLACK,
                         fontweight="bold" if bold else "normal",
                         fontstyle="italic" if italic else "normal", rotation=rot,
                         linespacing=1.15, zorder=6,
                         bbox=dict(fc="white", ec="none", pad=0.8) if bg else None)
        self.texts.append((t, inside, tag or s[:24]))
        return t

    def wrap(self, s, maxw, fs=7.5, bold=False):
        """Greedy word wrap using the real text width."""
        r = self.fig.canvas.get_renderer()
        out = []
        for para in s.split("\n"):
            words, line = para.split(" "), ""
            for w in words:
                cand = (line + " " + w).strip()
                t = self.ax.text(0, 0, cand, fontsize=fs, fontweight="bold" if bold else "normal")
                width = t.get_window_extent(r).width
                t.remove()
                if width <= maxw or not line:
                    line = cand
                else:
                    out.append(line)
                    line = w
            out.append(line)
        return "\n".join(out)

    def text_height(self, s, fs=7.5, bold=False):
        r = self.fig.canvas.get_renderer()
        t = self.ax.text(0, 0, s, fontsize=fs, fontweight="bold" if bold else "normal", linespacing=1.15)
        h = t.get_window_extent(r).height
        t.remove()
        return h

    def text_width(self, s, fs=7.5, bold=False):
        r = self.fig.canvas.get_renderer()
        t = self.ax.text(0, 0, s, fontsize=fs, fontweight="bold" if bold else "normal")
        w = t.get_window_extent(r).width
        t.remove()
        return w

    # ---------- shapes ----------
    def box(self, x, y, w, h, s="", fs=7.5, bold=False, lw=0.9, dashed=False, italic=False,
            ha="center", pad=4, wrap=True, rounded=0, fc="white", z=2):
        if rounded:
            from matplotlib.patches import FancyBboxPatch
            p = FancyBboxPatch((x, y), w, h, boxstyle=f"round,pad=0,rounding_size={rounded}",
                               fc=fc, ec=BLACK, lw=lw, ls="--" if dashed else "-", zorder=z)
        else:
            p = Rectangle((x, y), w, h, fc=fc, ec=BLACK, lw=lw, ls="--" if dashed else "-", zorder=z)
        self.ax.add_patch(p)
        sh = Shape(x, y, w, h)
        self.shapes.append(sh)
        if s:
            body = self.wrap(s, w - 2 * pad, fs, bold) if wrap else s
            if ha == "center":
                self.text(x + w / 2, y + h / 2, body, fs, bold=bold, italic=italic, inside=sh)
            else:
                self.text(x + pad, y + h / 2, body, fs, ha="left", bold=bold, italic=italic, inside=sh)
        return sh

    def ellipse(self, cx, cy, w, h, s="", fs=7.5, lw=0.9, pad=0.78):
        self.ax.add_patch(Ellipse((cx, cy), w, h, fc="white", ec=BLACK, lw=lw, zorder=2))
        sh = Shape(cx - w / 2, cy - h / 2, w, h)
        self.shapes.append(sh)
        if s:
            body = self.wrap(s, w * pad - 6, fs)
            self.text(cx, cy, body, fs, inside=Shape(cx - w * pad / 2, cy - h * 0.38, w * pad, h * 0.76))
        return sh

    def diamond(self, cx, cy, w, h, s="", fs=7, lw=0.9):
        self.ax.add_patch(Polygon([(cx, cy - h / 2), (cx + w / 2, cy), (cx, cy + h / 2), (cx - w / 2, cy)],
                                  closed=True, fc="white", ec=BLACK, lw=lw, zorder=2))
        sh = Shape(cx - w / 2, cy - h / 2, w, h)
        self.shapes.append(sh)
        if s:
            self.text(cx, cy, s, fs, inside=Shape(cx - w * 0.3, cy - h * 0.3, w * 0.6, h * 0.6))
        return sh

    def circle(self, cx, cy, r, filled=False, ring=False):
        if ring:
            self.ax.add_patch(Circle((cx, cy), r, fc="white", ec=BLACK, lw=0.9, zorder=3))
            self.ax.add_patch(Circle((cx, cy), r * 0.6, fc=BLACK, ec=BLACK, lw=0.5, zorder=4))
        else:
            self.ax.add_patch(Circle((cx, cy), r, fc=BLACK if filled else "white", ec=BLACK, lw=0.9, zorder=3))
        return Shape(cx - r, cy - r, 2 * r, 2 * r)

    def actor(self, cx, top, label, fs=7.5, s=1.0):
        """UML stick figure: head centre at (cx, top+5s)."""
        a = self.ax
        r = 5 * s
        a.add_patch(Circle((cx, top + r), r, fc="white", ec=BLACK, lw=0.9, zorder=3))
        a.plot([cx, cx], [top + 2 * r, top + 2 * r + 14 * s], color=BLACK, lw=0.9, zorder=3)
        a.plot([cx - 9 * s, cx + 9 * s], [top + 2 * r + 4 * s, top + 2 * r + 4 * s], color=BLACK, lw=0.9, zorder=3)
        a.plot([cx, cx - 8 * s], [top + 2 * r + 14 * s, top + 2 * r + 26 * s], color=BLACK, lw=0.9, zorder=3)
        a.plot([cx, cx + 8 * s], [top + 2 * r + 14 * s, top + 2 * r + 26 * s], color=BLACK, lw=0.9, zorder=3)
        self.text(cx, top + 2 * r + 26 * s + 7, label, fs, bold=True, bg=True)
        return Shape(cx - 10 * s, top, 20 * s, 2 * r + 26 * s + 14)

    # ---------- connectors ----------
    def line(self, pts, end=None, start=None, dashed=False, lw=0.8, z=1):
        """Polyline. end/start: None | 'open' | 'closed' | 'filled' | 'dia_open' | 'dia_filled'."""
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        shorten_end = {"open": 0, "closed": 8, "filled": 7, "dia_open": 0, "dia_filled": 0}.get(end, 0)
        shorten_start = {"open": 0, "closed": 8, "filled": 7, "dia_open": 12, "dia_filled": 12}.get(start, 0)
        P = [list(p) for p in pts]
        if shorten_end:
            P[-1] = self._back(P[-1], P[-2], shorten_end)
        if shorten_start:
            P[0] = self._back(P[0], P[1], shorten_start)
        self.ax.plot([p[0] for p in P], [p[1] for p in P], color=BLACK, lw=lw,
                     ls=(0, (4, 3)) if dashed else "-", zorder=z, solid_capstyle="butt")
        if end:
            self._head(pts[-1], pts[-2], end)
        if start:
            self._head(pts[0], pts[1], start)

    @staticmethod
    def _back(tip, frm, d):
        dx, dy = frm[0] - tip[0], frm[1] - tip[1]
        n = math.hypot(dx, dy) or 1
        return [tip[0] + dx / n * d, tip[1] + dy / n * d]

    def _head(self, tip, frm, kind):
        dx, dy = frm[0] - tip[0], frm[1] - tip[1]
        n = math.hypot(dx, dy) or 1
        ux, uy = dx / n, dy / n           # unit vector pointing back along the line
        px, py = -uy, ux                  # perpendicular
        if kind == "open":
            L, Wd = 7, 3.2
            a = (tip[0] + ux * L + px * Wd, tip[1] + uy * L + py * Wd)
            b = (tip[0] + ux * L - px * Wd, tip[1] + uy * L - py * Wd)
            self.ax.plot([a[0], tip[0], b[0]], [a[1], tip[1], b[1]], color=BLACK, lw=0.8, zorder=3,
                         solid_joinstyle="miter")
        elif kind in ("closed", "filled"):
            L, Wd = (8, 4.2) if kind == "closed" else (7, 2.8)
            a = (tip[0] + ux * L + px * Wd, tip[1] + uy * L + py * Wd)
            b = (tip[0] + ux * L - px * Wd, tip[1] + uy * L - py * Wd)
            self.ax.add_patch(Polygon([tip, a, b], closed=True, fc="white" if kind == "closed" else BLACK,
                                      ec=BLACK, lw=0.8, zorder=3))
        elif kind in ("dia_open", "dia_filled"):
            L, Wd = 12, 3.6
            mid = (tip[0] + ux * L / 2, tip[1] + uy * L / 2)
            far = (tip[0] + ux * L, tip[1] + uy * L)
            a = (mid[0] + px * Wd, mid[1] + py * Wd)
            b = (mid[0] - px * Wd, mid[1] - py * Wd)
            self.ax.add_patch(Polygon([tip, a, far, b], closed=True,
                                      fc="white" if kind == "dia_open" else BLACK, ec=BLACK, lw=0.8, zorder=3))

    # ---------- validation and output ----------
    def _bbox(self, t):
        return t.get_window_extent(self.fig.canvas.get_renderer())

    def validate(self) -> list[str]:
        self.fig.canvas.draw()
        r = self.fig.canvas.get_renderer()
        H = self.fig.get_figheight() * PT
        boxes = []
        for t, inside, tag in self.texts:
            bb = t.get_window_extent(r)
            # window coords have y up; convert to canvas coords (y down)
            x0, x1, y0, y1 = bb.x0, bb.x1, H - bb.y1, H - bb.y0
            boxes.append((x0, y0, x1, y1, tag, t.get_text()))
            if x0 < 0.5 or y0 < 0.5 or x1 > self.W - 0.5 or y1 > self.H - 0.5:
                self.problems.append(f"text outside canvas: {tag!r}")
            if inside is not None:
                tol = 1.0
                if x0 < inside.l - tol or x1 > inside.r + tol or y0 < inside.t - tol or y1 > inside.b + tol:
                    self.problems.append(f"text not inside its shape: {tag!r}")
        for i in range(len(boxes)):
            for j in range(i + 1, len(boxes)):
                a, b = boxes[i], boxes[j]
                if a[0] < b[2] - 0.8 and b[0] < a[2] - 0.8 and a[1] < b[3] - 0.8 and b[1] < a[3] - 0.8:
                    self.problems.append(f"text overlap: {a[4]!r} / {b[4]!r}")
        self.min_font = min((t.get_fontsize() for t, _, _ in self.texts), default=0)
        return self.problems

    def save(self, outdir: str | None = None):
        outdir = outdir or OUT_ROOT
        os.makedirs(outdir, exist_ok=True)
        problems = self.validate()
        self.fig.savefig(os.path.join(outdir, self.name + ".pdf"))
        self.fig.savefig(os.path.join(outdir, self.name + ".png"), dpi=200)
        self.fig.savefig(os.path.join(outdir, self.name + ".svg"))
        status = "OK" if not problems else "PROBLEMS"
        line = (f"{self.name}: {status}; canvas {self.W / PT:.2f} x {self.H / PT:.2f} in; "
                f"{len(self.texts)} labels; smallest font {self.min_font:.1f} pt")
        print(line)
        for p in problems:
            print("   -", p)
        plt.close(self.fig)
        return line, problems


def ell_pt(sh: Shape, tx: float, ty: float):
    """Point where the segment from the ellipse centre to (tx, ty) leaves the ellipse."""
    a, b = sh.w / 2, sh.h / 2
    dx, dy = tx - sh.cx, ty - sh.cy
    k = 1.0 / math.sqrt((dx / a) ** 2 + (dy / b) ** 2) if (dx or dy) else 0
    return (sh.cx + dx * k, sh.cy + dy * k)


# ---------- Gane-Sarson data flow diagram symbols ----------
def gs_process(c: Canvas, x, y, w, h, num, label, fs=7):
    """Rounded rectangle with a numbered header band."""
    from matplotlib.patches import FancyBboxPatch
    c.ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=5", fc="white",
                                  ec=BLACK, lw=0.9, zorder=2))
    c.ax.plot([x, x + w], [y + 13, y + 13], color=BLACK, lw=0.7, zorder=3)
    sh = Shape(x, y, w, h)
    c.shapes.append(sh)
    c.text(x + w / 2, y + 6.8, num, 6.8, bold=True, inside=Shape(x, y, w, 13))
    body = c.wrap(label, w - 8, fs)
    c.text(x + w / 2, y + 13 + (h - 13) / 2, body, fs, bold=True, inside=Shape(x, y + 13, w, h - 13))
    return sh


def gs_store(c: Canvas, x, y, w, h, sid, label, fs=6.8):
    """Open-ended rectangle with an identifier cell."""
    c.ax.plot([x, x + w], [y, y], color=BLACK, lw=0.9, zorder=3)
    c.ax.plot([x, x + w], [y + h, y + h], color=BLACK, lw=0.9, zorder=3)
    c.ax.plot([x, x], [y, y + h], color=BLACK, lw=0.9, zorder=3)
    c.ax.plot([x + 20, x + 20], [y, y + h], color=BLACK, lw=0.7, zorder=3)
    c.ax.add_patch(Rectangle((x, y), w, h, fc="white", ec="none", zorder=1))
    sh = Shape(x, y, w, h)
    c.shapes.append(sh)
    c.text(x + 10, y + h / 2, sid, 6.8, bold=True, inside=Shape(x, y, 20, h))
    c.text(x + 22 + (w - 24) / 2, y + h / 2, c.wrap(label, w - 28, fs), fs, inside=Shape(x + 20, y, w - 20, h))
    return sh


def entity(c: Canvas, x, y, w, h, label, fs=7.5):
    return c.box(x, y, w, h, label, fs, bold=True, lw=1.2)
