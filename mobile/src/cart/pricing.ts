/**
 * What each cart line is worth and whether it can still be bought, from the
 * catalogue as it is NOW (products and active discounts), not from the stored
 * snapshot. Pure. Totals here are for display: checkout is priced by the server.
 */
import type { Offer, Product } from '../products/types';
import { priceView, stockState, type PriceView } from '../products/view';
import { limitFor, type CartLine } from './logic';

export type LineProblem = 'gone' | 'out_of_stock';

export interface ResolvedLine {
  line: CartLine;
  /** The live product, or null when it could not be checked (catalogue not loaded) or is gone. */
  product: Product | null;
  /** False when the live catalogue was read and the product is not in it, or is out of stock. */
  available: boolean;
  problem: LineProblem | null;
  /** Price per unit now (the discounted one when a discount applies). */
  unit: number;
  display: PriceView;
  /** The most that can be bought now. */
  limit: number;
  stockLabel: string;
  /** unit x quantity; 0 when the line cannot be bought. */
  subtotal: number;
}

/** The per-unit price now: the discount's sale price when it really lowers the price. */
export function unitPrice(product: Product, offer?: Offer | null): number {
  return offer && offer.sale_price > 0 && offer.sale_price < product.price ? offer.sale_price : product.price;
}

const cents = (n: number) => Math.round(n * 100) / 100;

/**
 * `products` is null while the catalogue has not been read (or could not be):
 * lines are then drawn from their stored snapshot and treated as available,
 * and the screen says the figures are unconfirmed.
 */
export function resolveLines(lines: readonly CartLine[], products: ReadonlyMap<number, Product> | null, offers: ReadonlyMap<number, Offer>): ResolvedLine[] {
  return lines.map((line) => {
    if (products === null) {
      const snap = { id: line.productId, price: line.price } as Product;
      return {
        line,
        product: null,
        available: true,
        problem: null,
        unit: line.price,
        display: priceView(snap, null),
        limit: limitFor(line.stock),
        stockLabel: stockState(line.stock).label,
        subtotal: cents(line.price * line.quantity),
      };
    }
    const product = products.get(line.productId) ?? null;
    if (!product) {
      return { line, product: null, available: false, problem: 'gone', unit: line.price, display: priceView({ price: line.price } as Product, null), limit: 0, stockLabel: 'No longer available', subtotal: 0 };
    }
    const offer = offers.get(product.id) ?? null;
    const unit = unitPrice(product, offer);
    const stock = stockState(product.stock);
    const available = stock.inStock;
    return {
      line,
      product,
      available,
      problem: available ? null : 'out_of_stock',
      unit,
      display: priceView(product, offer),
      limit: limitFor(product.stock),
      stockLabel: stock.label,
      subtotal: available ? cents(unit * line.quantity) : 0,
    };
  });
}

/** The total of the lines that can be bought. */
export function cartSubtotal(resolved: readonly ResolvedLine[]): number {
  return cents(resolved.reduce((sum, r) => sum + r.subtotal, 0));
}
