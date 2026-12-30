"""Static product catalog for the 30% milestone."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Product:
    id: str
    name: str
    category: str
    price: float
    tags: list[str]
    image_url: str


CATALOG: list[Product] = [
    # ── Living Room ───────────────────────────────────────────────────
    Product("p001", "Modern 3-Seat Sofa",           "Living Room", 89_000, ["sofa", "modern", "neutral"],  "./assets/images/living_room/sofas/sofas_modern_01.jpg"),
    Product("p002", "L-Shaped Sectional Sofa",      "Living Room", 1_20_000, ["sectional", "modern", "large"], "./assets/images/living_room/sectionals/sectionals_modern_01.jpg"),
    Product("p003", "Glass Coffee Table",            "Living Room", 22_000, ["table", "glass", "minimalist"], "./assets/images/living_room/coffee_tables/coffee_tables_modern_01.jpg"),
    Product("p004", "Modern Accent Armchair",        "Living Room", 35_000, ["chair", "accent", "modern"],  "./assets/images/living_room/armchairs/armchairs_modern_01.jpg"),
    Product("p005", "Wooden TV Unit",                "Living Room", 45_000, ["storage", "wood", "modern"],  "./assets/images/living_room/tv_stands/tv_stands_modern_01.jpg"),

    # ── Bedroom ───────────────────────────────────────────────────────
    Product("p006", "Queen Size Platform Bed",       "Bedroom",    75_000, ["bed", "modern", "platform"],   "./assets/images/bedroom/beds/beds_modern_03.jpg"),
    Product("p007", "Wardrobe with Mirror",          "Bedroom",    55_000, ["wardrobe", "storage", "mirror"], "./assets/images/bedroom/wardrobes/wardrobes_modern_01.jpg"),
    Product("p008", "Bedside Table (Set of 2)",      "Bedroom",    18_000, ["table", "bedroom", "storage"], "./assets/images/bedroom/nightstands/nightstands_modern_01.jpg"),
    Product("p009", "Chest of Drawers",              "Bedroom",    32_000, ["storage", "drawers", "modern"], "./assets/images/bedroom/chests_of_drawers/chests_of_drawers_modern_01.jpg"),

    # ── Dining Room ───────────────────────────────────────────────────
    Product("p010", "Wooden Dining Table (6-seat)",  "Dining Room", 65_000, ["dining", "table", "wood"],    "./assets/images/dining_room_kitchen/dining_tables/dining_tables_modern_01.jpg"),
    Product("p011", "Upholstered Dining Chair Set",  "Dining Room", 28_000, ["dining", "chair", "upholstered"], "./assets/images/dining_room_kitchen/dining_chairs/dining_chairs_modern_01.jpg"),
    Product("p012", "Bar Stool Set (2-pack)",        "Dining Room", 16_000, ["stool", "bar", "modern"],     "./assets/images/dining_room_kitchen/bar_stools/bar_stools_modern_01.jpg"),

    # ── Home Office ───────────────────────────────────────────────────
    Product("p013", "Ergonomic Office Chair",        "Office",     32_000, ["chair", "ergonomic", "office"], "./assets/images/home_office/office_chairs/office_chairs_modern_01.jpg"),
    Product("p014", "Minimalist Office Desk",        "Office",     40_000, ["desk", "minimalist", "office"], "./assets/images/home_office/desks/desks_modern_01.jpg"),
    Product("p015", "Modern Credenza",               "Office",     25_000, ["storage", "credenza", "modern"],  "./assets/images/home_office/credenzas/credenzas_modern_01.jpg"),

    # ── Outdoor ───────────────────────────────────────────────────────
    Product("p016", "Patio Dining Set (4-seat)",     "Outdoor",    45_000, ["outdoor", "dining", "patio"], "./assets/images/outdoor/patio_dining_sets/patio_dining_sets_modern_01.jpg"),
    Product("p017", "Chaise Lounge Chair",           "Outdoor",    20_000, ["outdoor", "lounge", "garden"], "./assets/images/outdoor/chaise_lounges/chaise_lounges_modern_01.jpg"),
]

CATEGORIES = sorted({p.category for p in CATALOG})


def get_all_products() -> list[Product]:
    return CATALOG


def get_products_by_category(category: str) -> list[Product]:
    return [p for p in CATALOG if p.category == category]


def get_product_by_id(product_id: str) -> Product | None:
    return next((p for p in CATALOG if p.id == product_id), None)
