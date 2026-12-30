import { MAX_QTY } from './logic';
import type { CartAddResult } from './store';

/** What to tell the shopper after an "Add to cart" press. Pure. */
export function cartMessage(result: CartAddResult): { text: string; tone: 'error' | 'info' } {
  switch (result.outcome) {
    case 'added':
      return { text: result.quantity > 1 ? `Added to your cart. You now have ${result.quantity}.` : 'Added to your cart.', tone: 'info' };
    case 'capped':
    case 'at_limit': {
      const reason = result.limitReason === 'max' ? `You can buy up to ${MAX_QTY} of one item.` : `Only ${result.limit} in stock.`;
      return result.outcome === 'capped'
        ? { text: `${reason} Your cart now has the most allowed: ${result.quantity}.`, tone: 'info' }
        : { text: `${reason} You already have ${result.quantity} in your cart.`, tone: 'error' };
    }
    case 'out_of_stock':
      return { text: 'This product is out of stock.', tone: 'error' };
    default:
      return { text: 'Your cart is not ready yet. Please try again in a moment.', tone: 'error' };
  }
}
