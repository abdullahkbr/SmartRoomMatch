import * as WebBrowser from 'expo-web-browser';

import { openCheckout } from './browser';
import { pendingStore } from './store';

export { pendingStore };

/** Opens Safepay's page in the system browser (Android Custom Tabs). */
export const openInBrowser = (url: string) => openCheckout((u) => WebBrowser.openBrowserAsync(u), url);

export { usePendingPayment } from './hooks';
export { availableMethods, fetchPaymentInfo, METHOD_LABEL, resolveMethod } from './methods';
export type { PaymentInfo, PaymentMethod } from './methods';
export { POLL_DELAYS_MS, pollPaymentStatus } from './polling';
export type { PollOutcome } from './polling';
export { checkPayment, describeStatus, openPaymentSession, validateCheckoutUrl } from './safepay';
export type { PaymentCheck, PaymentStatus, StatusView } from './safepay';
export type { PendingPayment } from './pending';
export { cameBackToApp } from './browser';
