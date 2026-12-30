/**
 * Loads the catalogue from the backend and keeps what it has loaded for a minute,
 * so moving between Home, Shop and a product does not ask the server again for
 * the same thing. Framework-free: the API client is passed in (see ./index.ts).
 *
 * The backend has no pagination: GET /api/products returns every visible product,
 * so the list is loaded whole and a refresh fetches it again.
 */
import { routes } from '../api/routes';
import { ApiError, isApiError } from '../api/errors';
import type { Offer, Product, ProductQuery } from './types';
import { normalizeQuery, parseOffers, parseProduct, parseProducts, queryKey } from './view';

/** The slice of the API client this needs. */
export interface CatalogueApi {
  get<T>(path: string, options?: { query?: Record<string, string | number | boolean | null | undefined> }): Promise<T>;
}

export interface CatalogueOptions {
  api: CatalogueApi;
  now?: () => number;
  /** How long a loaded answer is reused, in milliseconds. */
  ttlMs?: number;
}

export interface LoadOptions {
  /** Skip the saved answer and ask the server (pull-to-refresh, Try again). */
  force?: boolean;
}

interface Entry<T> {
  at: number;
  value: T;
}

const UNREADABLE = 'The server sent a product list the app could not read.';

/** The message to show for a failed load. */
export function describeLoadError(error: unknown): string {
  if (isApiError(error)) return error.message;
  return 'Something went wrong. Please try again.';
}

export function createCatalogue({ api, now = Date.now, ttlMs = 60_000 }: CatalogueOptions) {
  const lists = new Map<string, Entry<Product[]>>();
  const byId = new Map<number, Product>();
  let categoryList: Entry<string[]> | null = null;
  let offerList: Entry<Map<number, Offer>> | null = null;
  const inFlight = new Map<string, Promise<unknown>>();

  const fresh = (entry: Entry<unknown> | null | undefined): boolean => !!entry && now() - entry.at < ttlMs;

  /** One request per key at a time: two screens asking together share the answer. */
  function once<T>(key: string, run: () => Promise<T>): Promise<T> {
    const running = inFlight.get(key);
    if (running) return running as Promise<T>;
    const promise = run().finally(() => inFlight.delete(key));
    inFlight.set(key, promise);
    return promise;
  }

  function remember(products: Product[]) {
    for (const p of products) byId.set(p.id, p);
  }

  return {
    /** What is already loaded for this query, without asking the server (may be a little old). */
    cachedProducts(query: ProductQuery = {}): Product[] | null {
      return lists.get(queryKey(query))?.value ?? null;
    },

    /** A product seen in any list, for showing something at once while the page loads. */
    peek(id: number): Product | null {
      return byId.get(id) ?? null;
    },

    cachedOffers(): Map<number, Offer> | null {
      return offerList?.value ?? null;
    },

    cachedCategories(): string[] | null {
      return categoryList?.value ?? null;
    },

    async products(query: ProductQuery = {}, { force = false }: LoadOptions = {}): Promise<Product[]> {
      const key = queryKey(query);
      const saved = lists.get(key);
      if (!force && saved && fresh(saved)) return saved.value;
      return once(`list:${key}`, async () => {
        const q = normalizeQuery(query.q);
        const raw = await api.get<unknown>(routes.products, {
          query: { category: query.category?.trim() || undefined, q: q || undefined },
        });
        const products = parseProducts(raw);
        if (!products) throw new ApiError('invalid_response', UNREADABLE);
        lists.set(key, { at: now(), value: products });
        remember(products);
        return products;
      });
    },

    async categories({ force = false }: LoadOptions = {}): Promise<string[]> {
      if (!force && categoryList && fresh(categoryList)) return categoryList.value;
      return once('categories', async () => {
        const raw = await api.get<unknown>(routes.productCategories);
        if (!Array.isArray(raw)) throw new ApiError('invalid_response', UNREADABLE);
        const names = raw.filter((c): c is string => typeof c === 'string' && c.trim() !== '');
        categoryList = { at: now(), value: names };
        return names;
      });
    },

    /**
     * Discounts applying now, by product id. A failure is not an error for the
     * shopper: prices simply show without a discount (checkout asks the server
     * again), as on the website. A failed load is not remembered.
     */
    async offers({ force = false }: LoadOptions = {}): Promise<Map<number, Offer>> {
      if (!force && offerList && fresh(offerList)) return offerList.value;
      return once('offers', async () => {
        try {
          const raw = await api.get<unknown>(routes.discountsActive);
          const list = parseOffers(raw);
          if (!list) return offerList?.value ?? new Map();
          const map = new Map(list.map((o) => [o.product_id, o] as const));
          offerList = { at: now(), value: map };
          return map;
        } catch {
          return offerList?.value ?? new Map();
        }
      });
    },

    /** One product, always fresh from the server (stock changes). A 404 means it is gone. */
    async product(id: number): Promise<Product> {
      return once(`product:${id}`, async () => {
        const product = parseProduct(await api.get<unknown>(routes.productById(id)));
        if (!product) throw new ApiError('invalid_response', 'The server sent a product the app could not read.');
        byId.set(product.id, product);
        return product;
      });
    },

    /** Forget everything (after sign-out, so the next customer starts clean). */
    clear() {
      lists.clear();
      byId.clear();
      categoryList = null;
      offerList = null;
    },
  };
}

export type Catalogue = ReturnType<typeof createCatalogue>;
