"""UML class box helper (three compartments, shows only compartments that have members)."""
from dl import Shape

FS = 6.0
LH = 8.6

def klass(c, x, y, w, name, attrs=(), methods=(), fs=FS, stereotype=None, head_h=15, name_fs=7, lh=None, empty_ops=False):
    LH_ = lh or LH
    head = head_h + (9 if stereotype else 0)
    ha = len(attrs) * LH_ + 5 if attrs else 0
    hm = len(methods) * LH_ + 5 if methods else (12 if empty_ops else 0)
    h = head + ha + hm
    c.box(x, y, w, head, "", lw=1.0)
    sh_name = Shape(x, y, w, head)
    if stereotype:
        c.text(x + w / 2, y + 7.5, f"«{stereotype}»", fs, inside=sh_name, tag=name + "st")
        c.text(x + w / 2, y + 19, name, name_fs, bold=True, inside=sh_name, tag=name)
    else:
        c.text(x + w / 2, y + head / 2, name, name_fs, bold=True, inside=sh_name, tag=name)
    body = Shape(x, y + head, w, ha + hm)
    c.box(x, y + head, w, ha + hm, "", lw=1.0)
    if attrs and hm:
        c.ax.plot([x, x + w], [y + head + ha, y + head + ha], color="black", lw=0.8, zorder=3)
    for i, a in enumerate(attrs):
        c.text(x + 4, y + head + 2.5 + LH_ * i + LH_ / 2, a, fs, ha="left", inside=body, tag=f"{name}.{a[:16]}")
    for i, m in enumerate(methods):
        c.text(x + 4, y + head + ha + 2.5 + LH_ * i + LH_ / 2, m, fs, ha="left", inside=body, tag=f"{name}.{m[:16]}")
    return Shape(x, y, w, h)
