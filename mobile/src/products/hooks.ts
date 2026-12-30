import { useCallback, useEffect, useRef, useState } from 'react';

import { isApiError } from '../api/errors';
import { catalogue } from './instance';
import { describeLoadError } from './catalogue';
import type { Offer, Product, ProductQuery } from './types';

const NO_OFFERS: ReadonlyMap<number, Offer> = new Map();

export interface ProductListState {
  products: Product[];
  offers: ReadonlyMap<number, Offer>;
  /** loading: nothing to show yet. ready: products are shown (they may be refreshing). error: nothing to show and the load failed. */
  status: 'loading' | 'ready' | 'error';
  error: string | null;
  refreshing: boolean;
  refresh: () => void;
  retry: () => void;
}

/**
 * The product list for one category and search. Answers already loaded are shown
 * at once; a newer request always wins over an older one that finishes late.
 */
export function useProductList(query: ProductQuery): ProductListState {
  const category = query.category ?? null;
  const q = query.q ?? null;
  const [state, setState] = useState(() => {
    const cached = catalogue.cachedProducts({ category, q });
    return {
      products: cached ?? ([] as Product[]),
      offers: (catalogue.cachedOffers() ?? NO_OFFERS) as ReadonlyMap<number, Offer>,
      status: (cached ? 'ready' : 'loading') as ProductListState['status'],
      error: null as string | null,
      refreshing: false,
    };
  });
  const latest = useRef(0);

  const load = useCallback(
    async (force: boolean, pull: boolean) => {
      const mine = ++latest.current;
      const cached = catalogue.cachedProducts({ category, q });
      setState((s) => ({
        ...s,
        products: cached ?? (force ? s.products : []),
        status: cached || (force && s.products.length) ? 'ready' : 'loading',
        error: null,
        refreshing: pull,
      }));
      try {
        const [products, offers] = await Promise.all([catalogue.products({ category, q }, { force }), catalogue.offers({ force })]);
        if (mine !== latest.current) return;
        setState({ products, offers, status: 'ready', error: null, refreshing: false });
      } catch (e) {
        if (mine !== latest.current) return;
        const message = describeLoadError(e);
        // A failed refresh keeps what is on screen; only an empty screen becomes an error.
        setState((s) => (s.products.length ? { ...s, status: 'ready', refreshing: false, error: message } : { ...s, status: 'error', refreshing: false, error: message }));
      }
    },
    [category, q],
  );

  useEffect(() => {
    void load(false, false);
    return () => {
      latest.current++; // leaving: ignore a late answer
    };
  }, [load]);

  const refresh = useCallback(() => void load(true, true), [load]);
  const retry = useCallback(() => void load(true, false), [load]);
  return { ...state, refresh, retry };
}

export function useCategories(): string[] {
  const [names, setNames] = useState<string[]>(() => catalogue.cachedCategories() ?? []);
  useEffect(() => {
    let live = true;
    catalogue
      .categories()
      .then((list) => live && setNames(list))
      .catch(() => {}); // the "All" filter still works without them
    return () => {
      live = false;
    };
  }, []);
  return names;
}

export interface ProductState {
  product: Product | null;
  offer: Offer | null;
  /** gone: the server says it does not exist (deleted or hidden). */
  status: 'loading' | 'ready' | 'gone' | 'error';
  error: string | null;
  retry: () => void;
}

/** One product: what the list already loaded is shown at once, then replaced by the server's current answer. */
export function useProduct(id: number): ProductState {
  const [product, setProduct] = useState<Product | null>(() => catalogue.peek(id));
  const [offer, setOffer] = useState<Offer | null>(() => catalogue.cachedOffers()?.get(id) ?? null);
  const [status, setStatus] = useState<ProductState['status']>(() => (catalogue.peek(id) ? 'ready' : 'loading'));
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let live = true;
    setError(null);
    if (!catalogue.peek(id)) setStatus('loading');
    catalogue
      .product(id)
      .then(async (p) => {
        const offers = await catalogue.offers();
        if (!live) return;
        setProduct(p);
        setOffer(offers.get(p.id) ?? null);
        setStatus('ready');
      })
      .catch((e) => {
        if (!live) return;
        if (isApiError(e) && (e.status === 404 || e.status === 422)) {
          setProduct(null);
          setStatus('gone');
          return;
        }
        setError(describeLoadError(e));
        setStatus((s) => (s === 'ready' ? 'ready' : 'error'));
      });
    return () => {
      live = false;
    };
  }, [id, attempt]);

  const retry = useCallback(() => setAttempt((n) => n + 1), []);
  return { product, offer, status, error, retry };
}
