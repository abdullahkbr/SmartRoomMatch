import { Platform, type TextStyle } from 'react-native';

/** The platform's own serif (Georgia on iOS, Noto Serif on Android): no font package needed. */
export const serif = Platform.select({ ios: 'Georgia', default: 'serif' });

/**
 * Text styles. The website uses Inter with system fallbacks; the app starts on
 * the platform's own font, which is what that fallback list resolves to, and
 * can bundle Inter later without touching any screen.
 */
export const typography = {
  title: { fontSize: 26, fontWeight: '700', lineHeight: 32 },
  heading: { fontSize: 20, fontWeight: '700', lineHeight: 26 },
  subheading: { fontSize: 16, fontWeight: '600', lineHeight: 22 },
  body: { fontSize: 16, fontWeight: '400', lineHeight: 22 },
  small: { fontSize: 14, fontWeight: '400', lineHeight: 20 },
  caption: { fontSize: 12, fontWeight: '500', lineHeight: 16 },
  displayLarge: { fontFamily: serif, fontSize: 34, fontWeight: '700', lineHeight: 40, letterSpacing: -0.3 },
  display: { fontFamily: serif, fontSize: 24, fontWeight: '700', lineHeight: 30 },
  displaySmall: { fontFamily: serif, fontSize: 19, fontWeight: '700', lineHeight: 25 },
  eyebrow: { fontSize: 12, fontWeight: '600', lineHeight: 16, letterSpacing: 1.2, textTransform: 'uppercase' },
  button: { fontSize: 16, fontWeight: '600', lineHeight: 20 },
} as const satisfies Record<string, TextStyle>;

export type TypographyName = keyof typeof typography;
