/** Shapes of the catalogue replies, taken from backend/app/api/products.py (ProductOut) and discounts.py (ActiveOfferOut). */

export interface Product {
  id: number;
  name: string;
  /** The room, e.g. "Living Room". */
  category: string;
  /** The furniture type, stored with underscores, e.g. "coffee_tables". */
  subcategory: string;
  price: number;
  tags: string[];
  /** "./assets/thumbnails/..." (relative to the website) or an absolute address. */
  image_url: string;
  model_url: string | null;
  width_cm: number | null;
  depth_cm: number | null;
  height_cm: number | null;
  /** verified | model_measured | estimated | manual */
  dims_source: string | null;
  color: string | null;
  material: string | null;
  style: string | null;
  source: string | null;
  license: string | null;
  stock: number;
}

/** A discount that applies right now (GET /api/discounts/active). */
export interface Offer {
  product_id: number;
  sale_price: number;
  original_price: number;
  saved: number;
  /** e.g. "20% OFF". */
  label: string;
  in_stock: boolean;
  ends_at: string | null;
}

export interface ProductQuery {
  category?: string | null;
  /** Search text; the backend matches name, room and furniture type. */
  q?: string | null;
}
