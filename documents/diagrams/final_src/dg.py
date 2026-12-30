"""Tiny SVG diagram helper used by the *_final diagram scripts in this folder.

Layout is manual (every box and connector has explicit coordinates) so that
connectors are orthogonal, never pass through a box and never cross text.
"""
from html import escape

FONT = "Segoe UI, Arial, Helvetica, sans-serif"
MONO = "Consolas, 'Courier New', monospace"


class Diagram:
    def __init__(self, width, height, title=None):
        self.w, self.h = width, height
        self.parts = []
        if title:
            self.text(width / 2, 38, title, size=24, weight="bold", anchor="middle")

    # ── primitives ──
    def text(self, x, y, s, size=14, weight="normal", anchor="start", fill="#1d1d1d", italic=False, font=FONT):
        st = ' font-style="italic"' if italic else ""
        self.parts.append(f'<text x="{x:.1f}" y="{y:.1f}" font-family="{font}" font-size="{size}" '
                          f'font-weight="{weight}" text-anchor="{anchor}" fill="{fill}"{st}>{escape(s)}</text>')

    def rect(self, x, y, w, h, fill="#fff", stroke="#333", sw=1.5, rx=6, dash=None):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        self.parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" '
                          f'stroke="{stroke}" stroke-width="{sw}"{d}/>')

    def line(self, pts, dash=None, sw=1.6, color="#333", end=None, start=None):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        me = f' marker-end="url(#{end})"' if end else ""
        ms = f' marker-start="url(#{start})"' if start else ""
        p = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
        self.parts.append(f'<polyline points="{p}" fill="none" stroke="{color}" stroke-width="{sw}"{d}{me}{ms}/>')

    def label(self, x, y, s, size=12, anchor="middle", italic=True):
        # white backing so a label never sits on top of a line
        wpx = len(s) * size * 0.56 + 8
        x0 = x - wpx / 2 if anchor == "middle" else (x if anchor == "start" else x - wpx)
        self.parts.append(f'<rect x="{x0:.1f}" y="{y - size:.1f}" width="{wpx:.1f}" height="{size + 6:.1f}" fill="#fff"/>')
        self.text(x if anchor != "start" else x + 4, y, s, size=size, anchor=anchor, italic=italic, fill="#444")

    # ── composite shapes ──
    def box(self, x, y, w, h, title, lines=(), fill="#fff", stroke="#333", title_size=15, line_size=12.5, dash=None):
        self.rect(x, y, w, h, fill=fill, stroke=stroke, dash=dash)
        n = len(lines)
        block = title_size + 6 + n * (line_size + 4)
        ty = y + (h - block) / 2 + title_size
        self.text(x + w / 2, ty, title, size=title_size, weight="bold", anchor="middle")
        for i, s in enumerate(lines):
            self.text(x + w / 2, ty + 8 + (i + 1) * (line_size + 4) - 2, s, size=line_size, anchor="middle", fill="#333")
        return (x, y, w, h)

    def group(self, x, y, w, h, title, fill, note=None):
        self.rect(x, y, w, h, fill=fill, stroke="#555", sw=1.8, rx=10)
        self.text(x + 16, y + 26, title, size=16, weight="bold")
        if note:
            self.text(x + w - 16, y + 26, note, size=12.5, anchor="end", italic=True, fill="#444")

    def uml_class(self, x, y, w, name, attrs=(), methods=(), stereo=None, fill="#fff"):
        """UML class box; returns (x, y, w, h)."""
        lh = 17
        head = 28 + (16 if stereo else 0)
        h = head + max(1, len(attrs)) * lh + 10 + max(1, len(methods)) * lh + 10
        self.rect(x, y, w, h, fill=fill, stroke="#333", rx=3)
        cy = y + 20
        if stereo:
            self.text(x + w / 2, cy, f"«{stereo}»", size=11.5, anchor="middle", italic=True, fill="#555")
            cy += 16
        self.text(x + w / 2, cy, name, size=14.5, weight="bold", anchor="middle")
        y1 = y + head
        self.line([(x, y1), (x + w, y1)], sw=1)
        for i, a in enumerate(attrs):
            self.text(x + 8, y1 + 15 + i * lh, a, size=11.5, font=MONO)
        y2 = y1 + max(1, len(attrs)) * lh + 8
        self.line([(x, y2), (x + w, y2)], sw=1)
        for i, m in enumerate(methods):
            self.text(x + 8, y2 + 15 + i * lh, m, size=11.5, font=MONO)
        return (x, y, w, h)

    def svg(self):
        defs = """<defs>
<marker id="arrow" viewBox="0 0 10 10" refX="9.5" refY="5" markerWidth="9" markerHeight="9" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#333"/></marker>
<marker id="open" viewBox="0 0 12 12" refX="11" refY="6" markerWidth="11" markerHeight="11" orient="auto-start-reverse"><path d="M1,1 L11,6 L1,11" fill="none" stroke="#333" stroke-width="1.4"/></marker>
<marker id="tri" viewBox="0 0 14 14" refX="13" refY="7" markerWidth="14" markerHeight="14" orient="auto-start-reverse"><path d="M1,1 L13,7 L1,13 z" fill="#fff" stroke="#333" stroke-width="1.4"/></marker>
<marker id="diamond" viewBox="0 0 18 10" refX="17" refY="5" markerWidth="18" markerHeight="10" orient="auto-start-reverse"><path d="M1,5 L9,1 L17,5 L9,9 z" fill="#333"/></marker>
<marker id="odiamond" viewBox="0 0 18 10" refX="17" refY="5" markerWidth="18" markerHeight="10" orient="auto-start-reverse"><path d="M1,5 L9,1 L17,5 L9,9 z" fill="#fff" stroke="#333" stroke-width="1.3"/></marker>
</defs>"""
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" '
                f'viewBox="0 0 {self.w} {self.h}">{defs}<rect width="{self.w}" height="{self.h}" fill="#fff"/>'
                + "".join(self.parts) + "</svg>")

    def save(self, path):
        open(path, "w", encoding="utf-8").write(self.svg())
        print("wrote", path)
