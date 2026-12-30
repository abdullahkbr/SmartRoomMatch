import { ROUTES } from "../../../config.js";
import { apiFetch } from "./apiClient.js";
import { loadOutcome } from "../utils/productView.js";

const LOCAL_PRODUCTS = [];

const localCategories = () =>
  [...new Set(LOCAL_PRODUCTS.map((p) => p.category))].sort();
const localProducts = (cat) =>
  cat ? LOCAL_PRODUCTS.filter((p) => p.category === cat) : LOCAL_PRODUCTS;
const asArray = (value, fallback) => (Array.isArray(value) ? value : fallback);

export async function fetchCategories() {
  try {
    return asArray(await apiFetch(ROUTES.productCategories), localCategories());
  } catch {
    return localCategories();
  }
}

export async function fetchProducts(cat) {
  try {
    const products = await apiFetch(
      cat
        ? `${ROUTES.products}?category=${encodeURIComponent(cat)}`
        : ROUTES.products,
    );
    return asArray(products, localProducts(cat));
  } catch {
    return localProducts(cat);
  }
}

/** Products matching a free-text query, for the navbar's suggestion drawer. */
export async function searchProducts(q, limit = 6) {
  const term = String(q ?? "").trim();
  if (!term) return [];
  try {
    const rows = await apiFetch(
      `${ROUTES.products}?q=${encodeURIComponent(term)}`,
    );
    return asArray(rows, []).slice(0, limit);
  } catch {
    return [];
  }
}

/** Furniture types in the catalogue, optionally limited to one room. */
export async function fetchSubcategories(category) {
  try {
    const url = category
      ? `${ROUTES.products}/subcategories?category=${encodeURIComponent(category)}`
      : `${ROUTES.products}/subcategories`;
    return asArray(await apiFetch(url), []);
  } catch {
    return [];
  }
}

/** Colours present in the catalogue, narrowed to a room and furniture type. */
export async function fetchColors(category, subcategory) {
  const params = new URLSearchParams();
  if (category) params.set("category", category);
  if (subcategory) params.set("subcategory", subcategory);
  const query = params.toString();
  try {
    return asArray(
      await apiFetch(`${ROUTES.products}/colors${query ? `?${query}` : ""}`),
      [],
    );
  } catch {
    return [];
  }
}

/** One product, straight from the backend. */
export async function fetchProductById(id) {
  try {
    return await apiFetch(ROUTES.productById(id));
  } catch (err) {
    if (loadOutcome(err) === "gone") return null;
    throw err;
  }
}
