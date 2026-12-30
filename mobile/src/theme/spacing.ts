/** A 4-point scale. Use these instead of raw numbers so screens line up. */
export const spacing = {
  xs: 4,
  sm: 8,
  md: 12,
  lg: 16,
  xl: 24,
  xxl: 32,
} as const;

export const radius = {
  sm: 8,
  md: 12,
  lg: 16,
  xl: 22,
  pill: 999,
} as const;

/** The smallest comfortable touch target (Android and iOS guidance). */
export const MIN_TOUCH = 48;

/** Soft, warm shadows. `elevation` is what Android draws; the rest is iOS. */
export const shadows = {
  card: { shadowColor: '#3a3220', shadowOffset: { width: 0, height: 2 }, shadowOpacity: 0.08, shadowRadius: 8, elevation: 2 },
  raised: { shadowColor: '#3a3220', shadowOffset: { width: 0, height: 6 }, shadowOpacity: 0.14, shadowRadius: 16, elevation: 6 },
} as const;
