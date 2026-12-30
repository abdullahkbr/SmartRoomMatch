/**
 * Opening Safepay's hosted page in the system browser (Android Custom Tabs),
 * never inside the app: RoomFit does not see or collect card details.
 *
 * On Android the browser call resolves as soon as the tab has OPENED, not when
 * the customer closes it, and a close looks the same as paying. So nothing here
 * decides anything from the browser's result: after the customer comes back (the
 * app returns to the foreground, or they press "check"), the backend's status
 * endpoint is asked.
 */
export interface BrowserResult {
  type: string;
}

export type OpenBrowser = (url: string) => Promise<BrowserResult>;

export type OpenOutcome =
  | { opened: true; type: string }
  | { opened: false };

/** Opens the page. A browser that cannot open is reported, never treated as a payment result. */
export async function openCheckout(open: OpenBrowser, url: string): Promise<OpenOutcome> {
  try {
    const result = await open(url);
    return { opened: true, type: result.type };
  } catch {
    return { opened: false };
  }
}

/** The app went from the background back to the foreground. */
export function cameBackToApp(previous: string, next: string): boolean {
  return next === 'active' && previous !== 'active';
}
