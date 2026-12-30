"""Checks every class, attribute and operation drawn in diagrams 2a-2d against the source code (ast)."""
import ast, glob, os, re, runpy, sys
import uml
BACK = os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "backend", "app")
BACK = os.path.abspath(BACK)
classes = {}
for f in glob.glob(BACK + "/**/*.py", recursive=True):
    t = ast.parse(open(f, encoding="utf8").read())
    for n in t.body:
        if isinstance(n, ast.ClassDef):
            attrs, meths = set(), set()
            for m in n.body:
                if isinstance(m, ast.AnnAssign) and isinstance(m.target, ast.Name):
                    attrs.add(m.target.id.lstrip("_"))
                elif isinstance(m, ast.Assign):
                    for tg in m.targets:
                        if isinstance(tg, ast.Name): attrs.add(tg.id.lstrip("_"))
                elif isinstance(m, ast.FunctionDef):
                    meths.add(m.name.lstrip("_"))
                    if m.name == "__init__":
                        for s in ast.walk(m):
                            tgs = []
                            if isinstance(s, ast.Assign): tgs = s.targets
                            if isinstance(s, ast.AnnAssign): tgs = [s.target]
                            for tg in tgs:
                                if isinstance(tg, ast.Attribute) and isinstance(tg.value, ast.Name) and tg.value.id == "self":
                                    attrs.add(tg.attr.lstrip("_"))
            classes.setdefault(n.name, []).append((f, attrs, meths, [ast.unparse(b) for b in n.bases]))
rec = []
orig = uml.klass
def spy(c, x, y, w, name, attrs=(), methods=(), **k):
    rec.append((name, list(attrs), list(methods)))
    return orig(c, x, y, w, name, attrs, methods, **k)
uml.klass = spy
sys.modules["uml"].klass = spy
for s in ("d02_class",):
    runpy.run_path(os.path.join(os.path.dirname(__file__), s + ".py"))
bad = 0
for name, attrs, meths in rec:
    if name == "Base":
        continue
    cands = classes.get(name)
    if not cands:
        print("MISSING CLASS", name); bad += 1; continue
    # the layout_service Product is a dataclass, the models Product is an ORM class: accept either
    ok_attr = set().union(*[c[1] for c in cands]); ok_m = set().union(*[c[2] for c in cands])
    # ORM columns: Column(...) assignments are ast.Assign targets, already included
    for a in attrs:
        if a.startswith("   "): continue
        nm = re.match(r"[+\-#]\s*([A-Za-z_0-9]+)", a)
        if nm and nm.group(1).lstrip("_") not in ok_attr:
            print("ATTRIBUTE NOT IN SOURCE", name, a); bad += 1
    for m in meths:
        if m.startswith("   "): continue
        nm = re.match(r"[+\-#]\s*([A-Za-z_0-9]+)\(", m)
        if nm and nm.group(1).lstrip("_") not in ok_m:
            print("OPERATION NOT IN SOURCE", name, m); bad += 1
print("classes drawn:", len(rec), "problems:", bad)
print("RESULT:", "ALL CHECKS PASSED" if not bad else "FAILED")
