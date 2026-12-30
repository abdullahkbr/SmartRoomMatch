/**
 * The checkout submission, with the guards around it:
 *  - nothing is sent unless the form is valid, the server's quote covers exactly
 *    this cart, and (when the server requires it) the phone is verified;
 *  - only one submission runs at a time;
 *  - the cart is cleared (for the customer who ordered) only after the server
 *    confirmed the order, never after a failure or an unclear answer.
 */
import { buildOrderPayload, placeOrder, type OrderLineInput, type PlaceResult, type PlacedOrder } from './order';
import { quoteCovers, type CheckoutApi, type Quote } from './quote';
import { phoneStepDone, tokenFor, type OtpState } from './verification';
import { isValid, validateCheckout, type CheckoutValues } from './validation';

/** Lets one run at a time: a second press while one is running is ignored. */
export function createSubmitGuard() {
  let busy = false;
  return {
    get busy() {
      return busy;
    },
    async run<T>(job: () => Promise<T>): Promise<{ ran: true; value: T } | { ran: false }> {
      if (busy) return { ran: false };
      busy = true;
      try {
        return { ran: true, value: await job() };
      } finally {
        busy = false;
      }
    },
  };
}

export type SubmitInput = {
  /** Defaults to Cash on Delivery. */
  method?: 'cod' | 'safepay';
  api: CheckoutApi;
  values: CheckoutValues;
  lines: readonly OrderLineInput[];
  quote: Quote | null;
  otp: OtpState;
  /** The signed-in customer who is ordering (their cart is the one cleared). */
  ownerId: number;
  /** Called once, only after the server confirmed the order. */
  onPlaced: (order: PlacedOrder, ownerId: number) => void | Promise<void>;
};

export type SubmitResult = PlaceResult | { kind: 'blocked'; message: string };

export async function submitOrder({ api, values, lines, quote, otp, ownerId, onPlaced, method = 'cod' }: SubmitInput): Promise<SubmitResult> {
  if (!isValid(validateCheckout(values))) return { kind: 'blocked', message: 'Please complete your delivery details first.' };
  if (!quote || !quoteCovers(quote, lines)) return { kind: 'blocked', message: 'We could not confirm the price of everything in your cart. Go back to your cart and try again.' };
  if (!phoneStepDone(otp, values.phone)) return { kind: 'blocked', message: 'Please verify your phone number first.' };

  const payload = buildOrderPayload(values, lines, quote, tokenFor(otp, values.phone), method);
  const result = await placeOrder(api, payload);
  if (result.kind === 'placed') {
    try {
      await onPlaced(result.order, ownerId);
    } catch {
      /* the order exists; failing to tidy up must not turn a placed order into an error */
    }
  }
  return result;
}

/** Cash on Delivery. `onPlaced` clears the cart: the server confirmed the order. */
export const submitCodOrder = (input: SubmitInput): Promise<SubmitResult> => submitOrder({ ...input, method: 'cod' });

/**
 * Safepay, step one only: the order is created and held. `onPlaced` saves the
 * waiting payment (it must NOT clear the cart: that waits for a confirmed payment).
 */
export const submitSafepayOrder = (input: SubmitInput): Promise<SubmitResult> => submitOrder({ ...input, method: 'safepay' });
