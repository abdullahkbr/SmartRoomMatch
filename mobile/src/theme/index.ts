import { colors } from './colors';
import { MIN_TOUCH, radius, shadows, spacing } from './spacing';
import { typography } from './typography';

export const theme = { colors, spacing, radius, shadows, typography, minTouch: MIN_TOUCH } as const;
export type Theme = typeof theme;

export { colors, MIN_TOUCH, radius, shadows, spacing, typography };
