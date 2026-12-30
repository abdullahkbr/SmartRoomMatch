/**
 * The app's configuration, read from environment variables at build time.
 *
 * Expo inlines only variables named EXPO_PUBLIC_*, and only when written out in
 * full as below, so do not "tidy" these into a loop. Nothing secret belongs
 * here: every value ships inside the app.
 *
 * Moving from the PC on the local network to HTTPS hosting later means
 * changing the two values in .env, nothing else.
 */
import { baseUrlProblem, normalizeBaseUrl } from './urls';

const apiBaseUrl = normalizeBaseUrl(process.env.EXPO_PUBLIC_API_BASE_URL);
const webBaseUrl = normalizeBaseUrl(process.env.EXPO_PUBLIC_WEB_BASE_URL);

const problems = [
  baseUrlProblem('EXPO_PUBLIC_API_BASE_URL', apiBaseUrl),
  baseUrlProblem('EXPO_PUBLIC_WEB_BASE_URL', webBaseUrl),
].filter((p): p is string => p !== null);

export const config = {
  /** The FastAPI backend, e.g. http://192.168.x.y:8000 (https://api.example.com later). */
  apiBaseUrl,
  /** The existing website (serves product images, 3D models and the web room editor). */
  webBaseUrl,
  /** What is wrong with the two addresses above; empty when both look usable. */
  problems,
  /** True when both addresses are set to something other than the placeholder or localhost. */
  isConfigured: problems.length === 0,
  /** True while an address is plain http (fine on the local network; use https when hosted). */
  usesCleartext: apiBaseUrl.startsWith('http://') || webBaseUrl.startsWith('http://'),
} as const;

export type AppConfig = typeof config;
