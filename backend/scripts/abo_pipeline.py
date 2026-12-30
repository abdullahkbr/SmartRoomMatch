"""Acquire 3D furniture from Amazon Berkeley Objects (ABO) for the catalog."""

from __future__ import annotations

import argparse
import concurrent.futures as futures
import csv
import gzip
import hashlib
import io
import json
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.cv.glb_io import read_glb, write_glb  # noqa: E402
from app.data.furniture_types import TYPES, price_for, slugify  # noqa: E402

_BACKEND = Path(__file__).resolve().parents[1]
_REPO = _BACKEND.parent
_FRONTEND = _REPO / "frontend"

STORAGE = _BACKEND / "storage" / "abo"
META_DIR = STORAGE / "metadata"            # cached ABO metadata (git-ignored)
ORIGINALS = STORAGE / "originals"          # untouched downloads (git-ignored)
CANDIDATES = STORAGE / "candidates.json"   # classified, scored (git-ignored)
REGISTRY = STORAGE / "registry.json"       # per-asset licence and status
MANIFEST = _BACKEND / "storage" / "abo_manifest.json"   # what seed.py reads

#: Kept apart from `assets/models/` because build_catalog.py deletes and
#: rebuilds that folder on every run.
MODELS_OUT = _FRONTEND / "assets" / "models-abo"
MODEL_URL_PREFIX = "./assets/models-abo"
THUMBNAILS = _FRONTEND / "assets" / "thumbnails"

GLTF_CLI = _BACKEND / "tools" / "gltf" / "node_modules" / ".bin" / "gltf-transform.cmd"

BUCKET = "https://amazon-berkeley-objects.s3.amazonaws.com"
LISTING_PARTS = "0123456789abcdef"

LICENSE = {
    "source": "Amazon Berkeley Objects",
    "source_home": "https://amazon-berkeley-objects.s3.amazonaws.com/index.html",
    "creator": "Amazon.com",
    "license": "CC BY 4.0",
    "license_url": "https://creativecommons.org/licenses/by/4.0/",
    "license_verified_from": f"{BUCKET}/LICENSE-CC-BY-4.0.txt",
    "attribution": "3D model by Amazon.com, from the Amazon Berkeley Objects dataset, "
                   "licensed under CC BY 4.0. Modified: textures resized and re-encoded.",
    "commercial_use": "permitted (CC BY 4.0)",
    "modification": "permitted (CC BY 4.0); changes must be indicated",
    "distribution": "credit Amazon.com, link the licence, indicate changes, "
                    "no implied endorsement",
}

# ── Classification ────────────────────────────────────────────────────────

EXCLUDE = re.compile(
    r"\b(kids?|child|children'?s?|toddler|baby|infant|nursery|pet|dog|cat|"
    r"cover|slipcover|cushion|pillow|mattress|topper|gaming|massage|recliner|"
    r"reclining|futon|bean ?bag|folding|inflatable|replacement|hardware|"
    r"wall[- ]mounted|floating|hanging|organizer|cart|crib|bunk|loft|"
    r"set of [3-9]|piano|keyboard|lift[- ]top|lamp|chandelier|pendant|sconce|sports|component|high pedestal)\b", re.I)

#: A headboard sold on its own is not a bed; "bed with headboard" is.
HEADBOARD_ONLY = re.compile(r"\bheadboard\b", re.I)
WITH_HEADBOARD = re.compile(r"\b(with|and|&) headboard\b|\bbed frame\b", re.I)

#: Names that mark outdoor furniture: the same word ("sofa") means a different
#: product, with a different room, outdoors.
OUTDOOR = re.compile(r"\b(outdoor|patio|garden|balcony|porch|poolside)\b", re.I)

#: (pattern, subcategory), first match wins, so compound names come before the
#: words they contain: "coffee table" before "table", "sofa table" before "sofa".
RULES: tuple[tuple[str, str], ...] = (
    (r"\bsectional\b|\bl-shaped sofa|\bcorner sofa|\bmodular sofa", "sectionals"),
    (r"\bloveseat\b|\blove seat\b|\bsettee\b", "loveseats"),
    (r"\bsofa\b|\bcouch\b", "sofas"),
    (r"\bchairs? (and|with|&) ottoman\b", "accent_chairs"),
    (r"\bottoman\b|\bpouf\b|\bfootstool\b", "ottomans"),
    (r"\bdaybed\b", "daybeds"),
    (r"\bnightstand\b|\bnight stand\b|\bbedside\b", "nightstands"),
    (r"\bwardrobe\b|\barmoire\b", "wardrobes"),
    (r"\bdresser\b|\bchest of drawers\b|\bdrawer chest\b|\b\d-drawer chest\b", "chest_of_drawers"),
    (r"\btv stand\b|\btv unit\b|\btv cabinet\b|\bmedia console\b|\bmedia cabinet\b|"
     r"\bentertainment (center|centre|console)\b", "tv_stands"),
    # After TV stands, so a "media console table" is a TV stand.
    (r"\bsofa table\b|\bconsole table\b|\bentryway table\b|\bhall table\b", "consoles"),
    (r"\bsideboard\b|\bbuffet\b", "sideboards"),
    (r"\bdisplay cabinet\b|\bcurio\b|\bvitrine\b|\bcredenza\b|\bchina cabinet\b|"
     r"\bcrockery\b|\bhutch\b", "credenzas"),
    (r"\bshoe (cabinet|storage|rack|bench)\b", "shoe_cabinets"),
    (r"\bdressing table\b|\bvanity table\b|\bmakeup (table|vanity)\b", "dressing_tables"),
    (r"\bbookcase\b|\bbookshelf\b|\bbook shelf\b|\bshelving unit\b|\betagere\b", "bookshelves"),
    (r"\bcoffee table\b|\bcocktail table\b", "coffee_tables"),
    (r"\bend table\b|\bside table\b|\baccent table\b|\bnesting tables?\b", "end_tables"),
    (r"\bdining table\b|\bkitchen table\b|\bdining set\b", "dining_tables"),
    (r"\b(office|desk|task|executive|ergonomic|computer)\b.*\bchairs?\b", "office_chairs"),
    (r"\bdesk\b", "desks"),
    (r"\bbar ?stool\b|\bcounter(-height)? stool\b|\bcounter height stool\b", "bar_stools"),
    (r"\bdining (side |arm )?chairs?\b|\bkitchen chairs?\b|\bside chairs?\b", "dining_chairs"),
    (r"\baccent chair\b|\barmchair\b|\barm chair\b|\blounge chair\b|\bclub chair\b|"
     r"\bslipper chair\b|\bswivel chair\b|\bbarrel chair\b|\bwingback chair\b", "accent_chairs"),
    (r"\bbench\b", "benches"),
    (r"\b(king|queen|double|full|platform|upholstered|canopy|storage) bed\b|\bbed frame\b|"
     r"\bbed with headboard\b", "beds"),
)
_RULES = tuple((re.compile(p, re.I), sub) for p, sub in RULES)

#: Outdoor equivalents, used when the name says the piece is for outside.
OUTDOOR_TYPES = {
    "sofas": "outdoor_sofas", "sectionals": "outdoor_sofas", "loveseats": "outdoor_sofas",
    "accent_chairs": "outdoor_armchairs", "dining_chairs": "outdoor_chairs",
    "dining_tables": "outdoor_dining_tables", "coffee_tables": "outdoor_coffee_tables",
    "benches": "outdoor_benches", "daybeds": "outdoor_daybeds",
}

CONTEMPORARY = {
    "modern": 2, "contemporary": 2, "mid-century": 3, "midcentury": 3, "minimalist": 2,
    "scandinavian": 3, "curved": 3, "channel": 2, "channel-tufted": 3, "boucle": 3,
    "velvet": 2, "walnut": 2, "oak": 2, "acacia": 1, "marble": 3, "travertine": 3,
    "brass": 1, "gold": 1, "modular": 2, "tapered": 2, "rattan": 2, "cane": 2,
    "round": 1, "pedestal": 2, "platform": 2, "upholstered": 1, "sculpt": 3,
    "japandi": 3, "organic": 2, "slatted": 2, "fluted": 3, "leather": 1, "swivel": 1,
}
DATED = {
    "rustic": -2, "farmhouse": -2, "traditional": -2, "classic": -1, "reclaimed": -1,
    "nailhead": -2, "camelback": -3, "roll arm": -2, "rolled arm": -2, "pine": -1,
    "wire": -3, "basic": -2, "amazonbasics": -2, "metal frame": -1, "bonded": -1,
    "high gloss": -1, "piping": -1, "distressed": -2, "country": -2, "cottage": -1,
}

#: Neutral finishes suit the brief (beige, cream, taupe, grey, charcoal, natural
#: wood, black with walnut). Saturated colours are not excluded — only ranked lower.
NEUTRAL = re.compile(r"\b(beige|cream|ivory|oat|oatmeal|taupe|sand|linen|grey|gray|"
                     r"charcoal|stone|natural|walnut|oak|black|white|brown|camel|"
                     r"cognac|tan|mushroom|dove|slate|ash)\b", re.I)
LOUD = re.compile(r"\b(red|pink|orange|yellow|purple|lime|turquoise|teal|fuchsia|"
                  r"magenta|aqua)\b", re.I)

MATERIALS = (
    # "Faux leather" before "leather", or vinyl is sold as hide.
    ("boucle", "Bouclé"), ("velvet", "Velvet"), ("faux leather", "Faux leather"),
    ("leather", "Leather"),
    ("marble", "Marble"), ("travertine", "Travertine"), ("walnut", "Walnut"),
    ("oak", "Oak"), ("acacia", "Acacia"), ("mango", "Mango wood"), ("teak", "Teak"),
    ("rattan", "Rattan"), ("cane", "Cane"), ("linen", "Linen"), ("glass", "Glass"),
    ("metal", "Metal"), ("upholster", "Fabric"), ("fabric", "Fabric"), ("wood", "Wood"),
)
STYLES = (
    ("mid-century", "Mid-century modern"), ("midcentury", "Mid-century modern"),
    ("scandinavian", "Scandinavian"), ("japandi", "Japandi"),
    ("industrial", "Industrial"), ("farmhouse", "Farmhouse"), ("glam", "Glam"),
    ("traditional", "Traditional"), ("contemporary", "Contemporary"),
    ("minimalist", "Minimalist"), ("modern", "Modern"),
)

#: Filters on the mesh itself. Fewer faces than this is a primitive or a badly
#: decimated scan; more is too heavy for a phone to orbit smoothly.
MIN_FACES, MAX_FACES = 2_000, 400_000
#: Textures below this are visibly soft on a large piece like a sofa.
MIN_TEXTURE_PX = 1_024
#: A model whose measured size is outside this ratio of its type's typical
#: size has been misclassified ("table" on a 15cm tray) or mis-scaled.
SIZE_RATIO = (0.45, 2.0)

# ── Optimisation ──────────────────────────────────────────────────────────

#: Textures are re-encoded at this size first: 2048 keeps upholstery weave and
#: wood grain sharp at the sizes the viewer shows, and a sofa comes out ~3 MB.
TEXTURE_PX = 2_048
#: Fallback for the few models that are still above BUDGET at TEXTURE_PX.
TEXTURE_PX_FALLBACK = 1_536
BUDGET_BYTES = 6_000_000
JPEG_QUALITY = 85

# ── Download ──────────────────────────────────────────────────────────────

#: S3 serves ~1 MB/s per connection here; three in parallel roughly triples
#: throughput without being an unreasonable load on a public bucket.
WORKERS = 3
RETRIES = 4
TIMEOUT_S = 120


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _out(text: str) -> None:
    sys.stdout.buffer.write((text + "\n").encode("utf-8"))
    sys.stdout.flush()


# ── Registry ──────────────────────────────────────────────────────────────

def load_registry() -> dict[str, dict]:
    if REGISTRY.exists():
        return json.loads(REGISTRY.read_text(encoding="utf-8"))
    return {}


def save_registry(registry: dict[str, dict]) -> None:
    REGISTRY.parent.mkdir(parents=True, exist_ok=True)
    tmp = REGISTRY.with_suffix(".tmp")
    tmp.write_text(json.dumps(registry, indent=1, ensure_ascii=False, sort_keys=True),
                   encoding="utf-8")
    tmp.replace(REGISTRY)


def _set_status(entry: dict, status: str, reason: str | None = None) -> None:
    entry["status"] = status
    entry["status_reason"] = reason
    entry["status_at"] = _now()


# ── Stage: index ──────────────────────────────────────────────────────────

def _fetch_small(url: str, dest: Path) -> None:
    if dest.exists() and dest.stat().st_size > 0:
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    _out(f"  downloading {url.rsplit('/', 1)[-1]}")
    with urllib.request.urlopen(url, timeout=TIMEOUT_S) as response:
        dest.write_bytes(response.read())


def _english(listing: dict, key: str) -> str | None:
    values = listing.get(key) or []
    for preferred in ("en_US", "en_GB", "en_CA", "en_AU", "en_IN"):
        for value in values:
            if value.get("language_tag") == preferred and value.get("value"):
                return value["value"]
    for value in values:
        if str(value.get("language_tag", "")).startswith("en") and value.get("value"):
            return value["value"]
    return None


def _english_colour(listing: dict) -> str | None:
    for value in listing.get("color") or []:
        if str(value.get("language_tag", "")).startswith("en") and value.get("value"):
            return value["value"]
    for value in listing.get("color") or []:
        for std in value.get("standardized_values") or []:
            return std
    return None


def classify(name: str) -> str | None:
    lowered = name.lower()
    if EXCLUDE.search(lowered):
        return None
    if HEADBOARD_ONLY.search(lowered) and not WITH_HEADBOARD.search(lowered):
        return None
    for pattern, subcategory in _RULES:
        if pattern.search(lowered):
            if OUTDOOR.search(lowered):
                return OUTDOOR_TYPES.get(subcategory)
            return subcategory
    return None


def _brand_free_title(name: str, brand: str | None) -> str:
    """The product title without the retailer and brand prefix."""
    title = name.split(",")[0]
    title = re.sub(r"^\s*(an\s+)?(amazon brand|marca amazon|marque amazon|marchio amazon)\s*[-–—:]\s*",
                   "", title, flags=re.I)
    segments = [s for s in re.split(r"\s+[-–—]\s+", title) if s.strip()]
    title = next((s for s in segments if any(p.search(s) for p, _ in _RULES)), segments[0])
    for word in filter(None, [brand, *_HOUSE_BRANDS]):
        title = re.sub(rf"^\s*{re.escape(word)}\b\s*[-–—:]?\s*", "", title, flags=re.I)
    # One listing is a "Set of 2" chairs; the model is one chair.
    title = re.sub(r"\bset of \d+\s*", "", title, flags=re.I)
    return re.sub(r"\s+", " ", title).strip(" -–—")


#: Retailer house brands seen in the furniture listings, removed from names.
_HOUSE_BRANDS = ("AmazonBasics", "Amazon Basics", "Amazon Brand", "Rivet", "Stone & Beam",
                 "Movian", "Alkove", "Ravenna Home", "Artum Hill", "Vida Designs", "Rockpoint")


#: Words a product line name is never made of. Used to tell "Sloane" (a line
#: name, a trademark, dropped) from "Modern" (a description, kept).
_DESCRIPTIVE = set(
    "modern contemporary mid-century midcentury industrial rustic farmhouse classic "
    "traditional upholstered tufted round square rectangular oval curved channel "
    "velvet leather fabric wood wooden solid metal glass marble oak walnut acacia "
    "mango pine black white grey gray beige cream natural brown industrial "
    "minimalist scandinavian low high tall small large extra king queen double "
    "single full twin 2-drawer 3-drawer 4-drawer 5-drawer 6-drawer 7-drawer "
    "2-door 3-door 4-door 2-tier 3-tier 4-tier 5-tier storage swivel armless "
    "accent dining coffee end side console bar counter outdoor patio left right "
    "left-facing right-facing reversible convertible sectional sofa chair table bed "
    "desk bench ottoman dresser bookcase cabinet sideboard loveseat nightstand "
    "corner l-shaped tv media office executive ergonomic home writing computer "
    "rattan cane boucle linen faux the a an with and set of sliding geometric open "
    "low mirrored double space-age".split()
)


def display_name(title: str, subcategory: str) -> str:
    """A shop name with the product-line name removed."""
    words = title.split()
    if (len(words) > 2 and words[0].isalpha() and words[0][:1].isupper()
            and words[0].lower() not in _DESCRIPTIVE):
        words = words[1:]
    name = " ".join(words).strip() or TYPES[subcategory].label
    name = re.sub(r"\s*-\s*\d+(\.\d+)?\s*(inch|in|\")\b.*$", "", name, flags=re.I)
    # Title case without shouting acronyms ("TV") or hyphenated words.
    return " ".join(w if w.isupper() and len(w) <= 3 else w[:1].upper() + w[1:] for w in name.split())


def _first(pairs: tuple[tuple[str, str], ...], text: str) -> str | None:
    lowered = text.lower()
    for needle, label in pairs:
        if needle in lowered:
            return label
    return None


def score(text: str, colour: str | None, meta: dict) -> float:
    lowered = f"{text} {colour or ''}".lower()
    value = sum(w for k, w in CONTEMPORARY.items() if k in lowered)
    value += sum(w for k, w in DATED.items() if k in lowered)
    if NEUTRAL.search(lowered):
        value += 1.5
    if LOUD.search(lowered):
        value -= 2
    # Texture detail: 4K maps keep upholstery weave and wood grain crisp.
    value += 1.0 if meta["texture_px"] >= 4096 else 0.0
    # Geometric detail, with diminishing returns.
    value += min(2.0, meta["faces"] / 40_000)
    return round(value, 2)


def cmd_index(_args) -> int:
    _out("index: reading ABO metadata")
    _fetch_small(f"{BUCKET}/3dmodels/metadata/3dmodels.csv.gz", META_DIR / "3dmodels.csv.gz")
    for part in LISTING_PARTS:
        _fetch_small(f"{BUCKET}/listings/metadata/listings_{part}.json.gz",
                     META_DIR / f"listings_{part}.json.gz")

    models: dict[str, dict] = {}
    with gzip.open(META_DIR / "3dmodels.csv.gz", "rt", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            models[row["3dmodel_id"]] = row

    # One model can appear in several marketplaces' listings; collect them all
    # so an English name can be found even when the first listing is German.
    listings: dict[str, list[dict]] = defaultdict(list)
    for part in LISTING_PARTS:
        with gzip.open(META_DIR / f"listings_{part}.json.gz", "rt", encoding="utf-8") as handle:
            for line in handle:
                listing = json.loads(line)
                model_id = listing.get("3dmodel_id")
                if model_id in models:
                    listings[model_id].append(listing)

    stats = Counter()
    candidates: list[dict] = []
    for model_id, row in models.items():
        group = listings.get(model_id, [])
        listing = next((l for l in group if _english(l, "item_name")), None)
        if listing is None:
            stats["no English name"] += 1
            continue
        name = _english(listing, "item_name")
        subcategory = classify(name)
        if subcategory is None:
            stats["out of scope"] += 1
            continue
        furniture = TYPES[subcategory]

        meta = {
            "faces": int(row["faces"]), "vertices": int(row["vertices"]),
            "texture_px": int(float(row["image_height_max"] or 0)),
            "materials": int(row["materials"]),
        }
        # ABO is metres, X across, Y up, Z front-back.
        size = (float(row["extent_x"]) * 100, float(row["extent_z"]) * 100,
                float(row["extent_y"]) * 100)
        reject = None
        if not MIN_FACES <= meta["faces"] <= MAX_FACES:
            reject = f"faces {meta['faces']} outside {MIN_FACES}-{MAX_FACES}"
        elif meta["texture_px"] < MIN_TEXTURE_PX:
            reject = f"textures {meta['texture_px']}px < {MIN_TEXTURE_PX}px"
        else:
            # Compare the footprint's long and short sides, so a bed lying
            # along Z is not mistaken for one rotated wrongly.
            measured = sorted(size[:2]) + [size[2]]
            typical = sorted(furniture.size_cm[:2]) + [furniture.size_cm[2]]
            ratios = [m / t for m, t in zip(measured, typical)]
            if not all(SIZE_RATIO[0] <= r <= SIZE_RATIO[1] for r in ratios):
                reject = "size implausible for type " + "x".join(f"{s:.0f}" for s in size)
        if reject:
            stats["rejected: " + reject.split(" ")[0]] += 1
            continue

        brand = _english(listing, "brand")
        colour = _english_colour(listing)
        title = _brand_free_title(name, brand)
        candidates.append({
            "abo_id": model_id,
            "path": row["path"],
            "item_id": listing.get("item_id"),
            "domain": listing.get("domain_name"),
            "source_name": name,
            "brand": brand,
            "title": title,
            "name": display_name(title, subcategory),
            "subcategory": subcategory,
            "category": furniture.category,
            "colour_text": colour,
            "material": _first(MATERIALS, title),
            # From the title only: keyword lists name several styles at once
            # ("modern farmhouse industrial"), so they mislabel.
            "style": _first(STYLES, title),
            "size_cm": [round(s, 1) for s in size],
            **meta,
            # Colour variants of one product share a mesh; vertices and faces
            # together identify it.
            "geometry_key": f"{meta['vertices']}:{meta['faces']}",
            "family_key": f"{(brand or '').lower()}|{re.sub(r'[^a-z]+', ' ', title.lower()).strip()}",
            "score": score(title, colour, meta),
        })
        stats["eligible"] += 1

    candidates.sort(key=lambda c: (c["subcategory"], -c["score"]))
    CANDIDATES.parent.mkdir(parents=True, exist_ok=True)
    CANDIDATES.write_text(json.dumps(candidates, indent=1, ensure_ascii=False), encoding="utf-8")

    _out(f"\n{len(models)} models; {stats['eligible']} eligible")
    for key, count in sorted(stats.items()):
        if key != "eligible":
            _out(f"  {count:5d}  {key}")
    _out("\neligible by type (unique meshes / listings):")
    by_type: dict[str, list[dict]] = defaultdict(list)
    for c in candidates:
        by_type[c["subcategory"]].append(c)
    for sub, items in sorted(by_type.items()):
        _out(f"  {sub:22s} {len({c['geometry_key'] for c in items}):4d} / {len(items)}")
    _out(f"\nwrote {CANDIDATES.relative_to(_BACKEND)}")
    return 0


# ── Stage: select ─────────────────────────────────────────────────────────

#: Pilot quotas: breadth over depth, weighted toward what Pakistani living
#: rooms and bedrooms are furnished around (large seating, beds, storage).
PILOT_QUOTA = {
    "sofas": 2, "sectionals": 2, "loveseats": 1, "accent_chairs": 3, "ottomans": 1,
    "coffee_tables": 2, "end_tables": 1, "tv_stands": 1, "bookshelves": 1,
    "beds": 3, "nightstands": 1, "chest_of_drawers": 1, "wardrobes": 2,
    "dining_tables": 2, "dining_chairs": 2, "sideboards": 1, "credenzas": 1,
    "desks": 1, "office_chairs": 1, "benches": 1, "outdoor_sofas": 1,
}


EXPANSION_QUOTA = {
    "sofas": 10, "sectionals": 10, "loveseats": 4, "accent_chairs": 12, "ottomans": 5,
    "coffee_tables": 10, "end_tables": 9, "consoles": 4, "tv_stands": 6, "bookshelves": 6,
    "beds": 13, "nightstands": 7, "chest_of_drawers": 7, "wardrobes": 8, "dressing_tables": 3,
    "dining_tables": 10, "dining_chairs": 10, "sideboards": 6, "credenzas": 2,
    "desks": 7, "office_chairs": 7, "bar_stools": 5, "benches": 5, "daybeds": 1,
    "outdoor_sofas": 5, "outdoor_chairs": 2, "outdoor_coffee_tables": 1,
    "outdoor_dining_tables": 1,
}


def _interleave_styles(candidates: list[dict], min_score: float) -> list[dict]:
    """Within each type, take the best of each style in turn."""
    by_type: dict[str, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    for c in candidates:
        if c["score"] >= min_score:
            by_type[c["subcategory"]][c.get("style") or "unstated"].append(c)
    ordered: list[dict] = []
    for sub in sorted(by_type):
        styles = sorted(by_type[sub].items(), key=lambda kv: -kv[1][0]["score"])
        # Dated styles only fill what the current ones cannot.
        current = [q for style, q in styles if style not in DATED_STYLES]
        while any(current):
            for queue in current:
                if queue:
                    ordered.append(queue.pop(0))
        for style, queue in styles:
            if style in DATED_STYLES:
                ordered.extend(queue)
    return ordered


#: Styles that read as dated against the brief (contemporary, modern,
#: Scandinavian, Japandi); kept as a last resort rather than excluded.
DATED_STYLES = {"Farmhouse", "Traditional", "Industrial"}


def cmd_select(args) -> int:
    if not CANDIDATES.exists():
        _out("run `index` first")
        return 1
    candidates = json.loads(CANDIDATES.read_text(encoding="utf-8"))
    registry = load_registry()
    taken_geometry = {e["geometry_key"] for e in registry.values()}
    taken_family = {e["family_key"] for e in registry.values()}

    quota = dict(PILOT_QUOTA) if args.pilot else dict(EXPANSION_QUOTA) if args.expand else {}
    if args.per_type:
        quota = {sub: args.per_type for sub in {c["subcategory"] for c in candidates}}
    if args.types:
        quota = {sub: n for sub, n in quota.items() if sub in args.types.split(",")}
    wanted = {i.strip() for i in args.ids.split(",") if i.strip()}

    # What the registry already holds counts toward each type's quota, so
    # running `select` again tops types up rather than doubling them.
    picked = Counter(e["subcategory"] for e in registry.values()
                     if e["status"] not in ("rejected", "duplicate", "failed"))
    if not wanted:
        candidates = _interleave_styles(candidates, args.min_score)
    added = 0
    for c in candidates:
        sub = c["subcategory"]
        asset_id = f"abo-{c['abo_id']}"
        if asset_id in registry:
            continue
        if wanted:
            if c["abo_id"] not in wanted:
                continue
        elif picked[sub] >= quota.get(sub, 0) or c["score"] < args.min_score:
            continue
        # Same mesh in another colour, or the same product line in another
        # size: either way a shopper would see the same piece twice.
        if c["geometry_key"] in taken_geometry or c["family_key"] in taken_family:
            if wanted:
                _out(f"  skipped {c['abo_id']}: same mesh or product line as one already chosen")
            continue
        taken_geometry.add(c["geometry_key"])
        taken_family.add(c["family_key"])
        entry = {
            "asset_id": asset_id, **c, **LICENSE,
            "source_url": f"{BUCKET}/3dmodels/original/{c['path']}",
            "listing_url": f"https://www.{c['domain']}/dp/{c['item_id']}" if c.get("domain") else None,
            # ABO carries no dates. Nothing here is claimed to be new.
            "release_date": None,
            "design_label": "contemporary design (release date not verified)",
            "price_source": "project estimate from type and footprint (dataset has no price)",
        }
        _set_status(entry, "selected")
        registry[asset_id] = entry
        picked[sub] += 1
        added += 1
        if args.max and added >= args.max:
            break
    save_registry(registry)
    _out(f"selected {added} new model(s); registry holds {len(registry)}")
    for sub, n in sorted(picked.items()):
        _out(f"  {sub:22s} {n}")
    return 0


# ── Stage: fetch ──────────────────────────────────────────────────────────

def _download(url: str, dest: Path) -> int:
    """Download with resume."""
    part = dest.with_suffix(dest.suffix + ".part")
    for attempt in range(1, RETRIES + 1):
        have = part.stat().st_size if part.exists() else 0
        request = urllib.request.Request(url, headers={"Range": f"bytes={have}-"} if have else {})
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
                if have and response.status != 206:
                    have = 0          # server ignored the range: start over
                total = have + int(response.headers.get("Content-Length", 0))
                with part.open("ab" if have else "wb") as handle:
                    while chunk := response.read(1 << 20):
                        handle.write(chunk)
            if total and part.stat().st_size != total:
                raise IOError(f"short read {part.stat().st_size}/{total}")
            part.replace(dest)
            return dest.stat().st_size
        except urllib.error.HTTPError as exc:
            if exc.code == 416 and part.exists():      # already complete
                part.replace(dest)
                return dest.stat().st_size
            if exc.code in (401, 403, 404):
                raise                                  # retrying will not help
            error = exc
        except (urllib.error.URLError, OSError, TimeoutError) as exc:
            error = exc
        time.sleep(min(30, 2 ** attempt))
    raise IOError(f"failed after {RETRIES} attempts: {error}")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def _check_glb(path: Path) -> str | None:
    """Why a file is not a usable GLB, or None if it is."""
    data = path.read_bytes()[:12]
    if len(data) < 12 or data[:4] != b"glTF":
        return "not a GLB (bad magic)"
    declared = int.from_bytes(data[8:12], "little")
    if declared != path.stat().st_size:
        return f"truncated: header says {declared} bytes, file has {path.stat().st_size}"
    return None


def cmd_fetch(args) -> int:
    registry = load_registry()
    todo = [e for e in registry.values() if e["status"] in ("selected", "failed")]
    if args.local_only:
        # Register what an interrupted run already finished, without waiting
        # on the rest — so a batch can be processed while it is still arriving.
        todo = [e for e in todo if (ORIGINALS / f"{e['abo_id']}.glb").exists()]
    if args.limit:
        todo = todo[:args.limit]
    ORIGINALS.mkdir(parents=True, exist_ok=True)
    known_hashes = {e.get("original_sha256"): e["asset_id"] for e in registry.values()
                    if e.get("original_sha256")}
    _out(f"fetch: {len(todo)} model(s), {WORKERS} at a time")

    def work(entry: dict) -> tuple[dict, str | None]:
        dest = ORIGINALS / f"{entry['abo_id']}.glb"
        try:
            if not (dest.exists() and _check_glb(dest) is None):
                _download(entry["source_url"], dest)
            problem = _check_glb(dest)
            return entry, problem
        except Exception as exc:                       # reported, never fatal
            return entry, f"{type(exc).__name__}: {exc}"

    started = time.time()
    with futures.ThreadPoolExecutor(WORKERS) as pool:
        for n, (entry, problem) in enumerate(pool.map(work, todo), 1):
            dest = ORIGINALS / f"{entry['abo_id']}.glb"
            if problem:
                _set_status(entry, "failed", problem)
                _out(f"  [{n}/{len(todo)}] FAILED {entry['asset_id']}: {problem}")
            else:
                digest = _sha256(dest)
                entry["original_bytes"] = dest.stat().st_size
                entry["original_sha256"] = digest
                if digest in known_hashes and known_hashes[digest] != entry["asset_id"]:
                    _set_status(entry, "duplicate", f"same file as {known_hashes[digest]}")
                else:
                    known_hashes[digest] = entry["asset_id"]
                    _set_status(entry, "downloaded")
                _out(f"  [{n}/{len(todo)}] {entry['status']:10s} {entry['asset_id']} "
                     f"{entry['original_bytes'] / 1e6:6.1f} MB  {entry['name'][:48]}")
            save_registry(registry)
    _out(f"done in {time.time() - started:.0f}s")
    return 0


# ── Stage: optimize ───────────────────────────────────────────────────────

def _has_alpha(image) -> bool:
    if image.mode in ("RGBA", "LA") or (image.mode == "P" and "transparency" in image.info):
        alpha = image.convert("RGBA").getchannel("A")
        return alpha.getextrema()[0] < 255
    return False


def optimise_glb(source: Path, dest: Path, max_px: int) -> dict:
    """Re-encode a GLB's textures for the web and repack its binary chunk."""
    from PIL import Image

    gltf, binary = read_glb(source)
    image_views = {img["bufferView"]: i for i, img in enumerate(gltf.get("images", []))
                   if "bufferView" in img}

    new_binary = bytearray()
    textures_before = textures_after = 0
    for view_index, view in enumerate(gltf["bufferViews"]):
        start = view.get("byteOffset", 0)
        chunk = binary[start:start + view["byteLength"]]
        if view_index in image_views:
            textures_before += len(chunk)
            image_def = gltf["images"][image_views[view_index]]
            with Image.open(io.BytesIO(chunk)) as image:
                image.load()
                alpha = _has_alpha(image)
                image = image.convert("RGBA" if alpha else "RGB")
                if max(image.size) > max_px:
                    scale = max_px / max(image.size)
                    image = image.resize((round(image.width * scale), round(image.height * scale)),
                                         Image.LANCZOS)
                out = io.BytesIO()
                if alpha:
                    image.save(out, "PNG", optimize=True)
                    image_def["mimeType"] = "image/png"
                else:
                    image.save(out, "JPEG", quality=JPEG_QUALITY, optimize=True, progressive=False)
                    image_def["mimeType"] = "image/jpeg"
            chunk = out.getvalue()
            textures_after += len(chunk)
        # Every bufferView keeps 4-byte alignment, as accessors require.
        new_binary += b"\x00" * ((4 - len(new_binary) % 4) % 4)
        view["byteOffset"] = len(new_binary)
        view["byteLength"] = len(chunk)
        view["buffer"] = 0
        new_binary += chunk

    gltf["buffers"] = [{"byteLength": len(new_binary)}]
    gltf.setdefault("asset", {})["generator"] = "SmartRoomMatch abo_pipeline (from ABO MI2glTF)"
    gltf["asset"]["copyright"] = "Amazon.com, Amazon Berkeley Objects, CC BY 4.0 (modified)"
    dest.parent.mkdir(parents=True, exist_ok=True)
    write_glb(dest, gltf, bytes(new_binary))
    return {"textures_before": textures_before, "textures_after": textures_after}


def _validate(path: Path) -> tuple[int, int, str]:
    """Khronos glTF validation via gltf-transform. Returns (errors, warnings, note)."""
    if not GLTF_CLI.exists():
        return 0, 0, "validator not installed (cd backend/tools/gltf && npm install)"
    result = subprocess.run([str(GLTF_CLI), "validate", str(path), "--format", "csv"],
                            capture_output=True, text=True, encoding="utf-8", errors="replace",
                            shell=False, timeout=300)
    # One CSV table per severity section: code,message,severity,pointer with
    # severity 0 = error, 1 = warning (Khronos validator numbering).
    text = re.sub(r"\x1b\[[0-9;]*m", "", result.stdout + result.stderr)
    errors = warnings = 0
    codes: list[str] = []
    for row in csv.reader(line for line in text.splitlines() if line.count(",") >= 3):
        if len(row) < 4 or row[0] == "code":
            continue
        severity = row[-2].strip()
        if severity == "0":
            errors += 1
            codes.append(row[0])
        elif severity == "1":
            warnings += 1
    if result.returncode and not errors:
        errors, codes = 1, ["validator exited with an error"]
    return errors, warnings, ", ".join(codes[:3])


def cmd_optimize(args) -> int:
    registry = load_registry()
    todo = [e for e in registry.values()
            if e["status"] == "downloaded" or (args.force and e["status"] in ("optimized", "approved"))]
    _out(f"optimize: {len(todo)} model(s)")
    for n, entry in enumerate(todo, 1):
        source = ORIGINALS / f"{entry['abo_id']}.glb"
        slug = f"abo-{slugify(entry['name'])}"
        # Two products may clean to the same name; the ABO id keeps files apart.
        if any(e is not entry and e.get("slug") == slug for e in registry.values()):
            slug = f"{slug}-{entry['abo_id'].lower()}"
        dest = MODELS_OUT / entry["subcategory"] / f"{slug}.glb"
        try:
            sizes = optimise_glb(source, dest, TEXTURE_PX)
            if dest.stat().st_size > BUDGET_BYTES:
                sizes = optimise_glb(source, dest, TEXTURE_PX_FALLBACK)
            errors, warnings, note = _validate(dest)
        except Exception as exc:
            _set_status(entry, "failed", f"optimize: {type(exc).__name__}: {exc}")
            _out(f"  [{n}/{len(todo)}] FAILED {entry['asset_id']}: {exc}")
            save_registry(registry)
            continue
        entry.update({
            "slug": slug,
            "model_path": dest.relative_to(_FRONTEND).as_posix(),
            "model_url": f"{MODEL_URL_PREFIX}/{entry['subcategory']}/{slug}.glb",
            "optimized_bytes": dest.stat().st_size,
            "optimized_sha256": _sha256(dest),
            "texture_bytes_before": sizes["textures_before"],
            "texture_bytes_after": sizes["textures_after"],
            "validation_errors": errors,
            "validation_warnings": warnings,
            "validation_note": note or None,
        })
        if errors:
            _set_status(entry, "rejected", f"glTF validator: {errors} error(s) {note}".strip())
        else:
            # Awaiting a look at the rendered thumbnail before it is approved.
            _set_status(entry, "optimized")
        _out(f"  [{n}/{len(todo)}] {entry['status']:9s} {entry['original_bytes'] / 1e6:6.1f} -> "
             f"{entry['optimized_bytes'] / 1e6:5.2f} MB  val {errors}E/{warnings}W  {slug}")
        save_registry(registry)
    return 0


# ── Stage: review ─────────────────────────────────────────────────────────

def cmd_review(args) -> int:
    registry = load_registry()
    entry = registry.get(args.asset_id)
    if entry is None:
        _out(f"no asset {args.asset_id}")
        return 1
    if args.decision == "approve":
        if entry["status"] not in ("optimized", "approved"):
            _out(f"{args.asset_id} is {entry['status']}; only optimized models can be approved")
            return 1
        thumb = THUMBNAILS / entry["subcategory"] / f"{entry['slug']}.png"
        if not thumb.exists():
            _out(f"render its thumbnail first: {thumb.relative_to(_FRONTEND)}")
            return 1
        _set_status(entry, "approved", args.reason)
    else:
        _set_status(entry, "rejected", args.reason or "rejected on review")
    if args.name:
        entry["name"] = args.name
    # "-" clears a field that the title implied wrongly.
    for field in ("material", "style"):
        value = getattr(args, field)
        if value is not None:
            entry[field] = None if value == "-" else value
    if args.subcategory:
        entry["subcategory"] = args.subcategory
        entry["category"] = TYPES[args.subcategory].category
    save_registry(registry)
    _out(f"{args.asset_id}: {entry['status']}")
    return 0


# ── Stage: manifest ───────────────────────────────────────────────────────

def cmd_manifest(_args) -> int:
    registry = load_registry()
    entries = []
    for e in sorted(registry.values(), key=lambda e: (e["subcategory"], e["name"])):
        if e["status"] != "approved":
            continue
        w, d, h = e["size_cm"]
        furniture = TYPES[e["subcategory"]]
        entries.append({
            "slug": e["slug"],
            "name": e["name"],
            "type": furniture.label,
            "subcategory": e["subcategory"],
            "category": e["category"],
            "price": price_for(furniture, (w, d, h)),
            "width_cm": w, "depth_cm": d, "height_cm": h,
            "model_url": e["model_url"],
            "material": e.get("material"),
            "style": e.get("style"),
            "source": e["source"],
            "license": e["license"],
            "asset_id": e["asset_id"],
        })
    MANIFEST.write_text(json.dumps(entries, indent=1, ensure_ascii=False), encoding="utf-8")
    _out(f"wrote {len(entries)} approved product(s) to {MANIFEST.relative_to(_BACKEND)}")
    _write_credits(registry)
    return 0


def _write_credits(registry: dict[str, dict]) -> None:
    """The attribution CC BY requires, as data the credits page renders."""
    approved = [e for e in registry.values() if e["status"] == "approved"]
    credits = {
        "generated_at": _now(),
        "sources": [{
            "source": LICENSE["source"],
            "source_home": LICENSE["source_home"],
            "creator": LICENSE["creator"],
            "license": LICENSE["license"],
            "license_url": LICENSE["license_url"],
            "attribution": LICENSE["attribution"],
            "dataset_credit": "Dataset built by Matthieu Guillaumin, Thomas Dideriksen, "
                              "Kenan Deng, Himanshu Arora (Amazon.com), Jasmine Collins and "
                              "Jitendra Malik (UC Berkeley).",
            "changes": "Textures downscaled to at most 2048px and re-encoded (JPEG/PNG); "
                       "product names shortened; geometry unchanged.",
            "models": [{"name": e["name"], "abo_id": e["abo_id"], "source_url": e["source_url"]}
                       for e in sorted(approved, key=lambda e: e["name"])],
        }],
    }
    out = _FRONTEND / "assets" / "data" / "model-credits.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(credits, indent=1, ensure_ascii=False), encoding="utf-8")
    _out(f"wrote credits for {len(approved)} model(s) to {out.relative_to(_REPO)}")


# ── Stage: report ─────────────────────────────────────────────────────────

def _dir_bytes(path: Path) -> int:
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file()) if path.exists() else 0


def cmd_report(_args) -> int:
    registry = load_registry()
    existing_manifest = json.loads((_BACKEND / "storage" / "catalog_manifest.json")
                                   .read_text(encoding="utf-8"))
    existing_root = _FRONTEND / "assets" / "models"
    present = [e for e in existing_manifest if (_FRONTEND / e["model_url"].lstrip("./")).exists()]
    valid = [e for e in present if _check_glb(_FRONTEND / e["model_url"].lstrip("./")) is None]

    _out("EXISTING COLLECTION (catalog_manifest.json)")
    _out(f"  products listed          {len(existing_manifest)}")
    _out(f"  GLB files on disk        {len(present)}")
    _out(f"  of those, valid GLB      {len(valid)}")
    _out(f"  storage                  {_dir_bytes(existing_root) / 1e6:.0f} MB")

    statuses = Counter(e["status"] for e in registry.values())
    _out("\nABO PIPELINE (storage/abo/registry.json)")
    for status in ("selected", "downloaded", "optimized", "approved", "rejected",
                   "duplicate", "failed"):
        _out(f"  {status:24s} {statuses.get(status, 0)}")
    approved = [e for e in registry.values() if e["status"] == "approved"]
    if approved:
        sizes = [e["optimized_bytes"] for e in approved]
        largest = max(approved, key=lambda e: e["optimized_bytes"])
        _out(f"  approved avg size        {sum(sizes) / len(sizes) / 1e6:.2f} MB")
        _out(f"  approved largest         {largest['optimized_bytes'] / 1e6:.2f} MB ({largest['slug']})")
        _out("\n  approved by type:")
        for sub, n in sorted(Counter(e["subcategory"] for e in approved).items()):
            _out(f"    {sub:22s} {n}")
    rejected = [e for e in registry.values() if e["status"] in ("rejected", "failed", "duplicate")]
    if rejected:
        _out("\n  not used:")
        for e in rejected:
            _out(f"    {e['asset_id']:16s} {e['status']:9s} {e.get('status_reason')}")
    _out("\nSTORAGE")
    _out(f"  ABO originals (ignored)  {_dir_bytes(ORIGINALS) / 1e6:.0f} MB")
    _out(f"  ABO web models           {_dir_bytes(MODELS_OUT) / 1e6:.0f} MB")
    _out(f"  ABO metadata cache       {_dir_bytes(META_DIR) / 1e6:.0f} MB")
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("index").set_defaults(func=cmd_index)
    select = sub.add_parser("select")
    select.add_argument("--pilot", action="store_true", help="use the pilot quotas")
    select.add_argument("--expand", action="store_true", help="top types up to EXPANSION_QUOTA")
    select.add_argument("--per-type", type=int, default=0)
    select.add_argument("--types", default="")
    select.add_argument("--min-score", type=float, default=0.0)
    select.add_argument("--max", type=int, default=0)
    select.add_argument("--ids", default="", help="comma-separated ABO ids to select")
    select.set_defaults(func=cmd_select)
    fetch = sub.add_parser("fetch")
    fetch.add_argument("--limit", type=int, default=0)
    fetch.add_argument("--local-only", action="store_true",
                       help="only register files already downloaded")
    fetch.set_defaults(func=cmd_fetch)
    optimize = sub.add_parser("optimize")
    optimize.add_argument("--force", action="store_true")
    optimize.set_defaults(func=cmd_optimize)
    review = sub.add_parser("review")
    review.add_argument("asset_id")
    review.add_argument("decision", choices=["approve", "reject"])
    review.add_argument("--reason", default=None)
    review.add_argument("--name", default=None, help="correct the display name")
    review.add_argument("--subcategory", default=None, help="correct the type")
    review.add_argument("--material", default=None, help='correct the material ("-" clears it)')
    review.add_argument("--style", default=None, help='correct the style ("-" clears it)')
    review.set_defaults(func=cmd_review)
    sub.add_parser("manifest").set_defaults(func=cmd_manifest)
    sub.add_parser("report").set_defaults(func=cmd_report)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
