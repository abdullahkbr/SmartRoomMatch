/**
 * The customer's furniture colour preference. The colours offered are the ones the catalogue really has:
 *   GET /api/products/colors?category=&subcategory=  ->  [{ value, label, hex, count }], most-stocked first
 * (backend/app/api/products.py). The chosen colour is sent as `color` to the scan (POST /api/upload) and to
 * the automatic layout (POST /api/layout/auto), filters the furniture list, and is saved with the layout.
 */
import { useEffect, useState } from 'react';

import { api } from '../api';

export interface ColorOption {
  value: string;
  label: string;
  hex: string;
  count: number;
}

const isObject = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v);

export function parseColors(raw: unknown): ColorOption[] {
  if (!Array.isArray(raw)) return [];
  return raw.filter(isObject).flatMap((c) => {
    const value = typeof c.value === 'string' ? c.value : '';
    if (!value) return [];
    const hex = typeof c.hex === 'string' && /^#[0-9a-fA-F]{3,8}$/.test(c.hex) ? c.hex : '#BBBBBB';
    return [{ value, label: typeof c.label === 'string' && c.label ? c.label : value, hex, count: typeof c.count === 'number' ? c.count : 0 }];
  });
}

/** Colours in the catalogue (for one room when given). A failed load is an empty list: the preference is optional. */
export async function fetchColors(category: string | null): Promise<ColorOption[]> {
  try {
    return parseColors(await api.get<unknown>('/api/products/colors', { auth: false, query: { category: category || undefined } }));
  } catch {
    return [];
  }
}

/** The colours for a room, loaded when the room changes; an older answer never replaces a newer one. */
export function useColors(category: string | null, enabled = true): ColorOption[] {
  const [colors, setColors] = useState<ColorOption[]>([]);
  useEffect(() => {
    let live = true;
    setColors([]);
    if (enabled) void fetchColors(category).then((list) => live && setColors(list));
    return () => {
      live = false;
    };
  }, [category, enabled]);
  return colors;
}
