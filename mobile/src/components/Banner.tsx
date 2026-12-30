import { StyleSheet, Text } from 'react-native';

import { colors, radius, spacing, typography } from '../theme';

/** A short message above or below a form: an error (red) or a notice (olive). */
export function Banner({ message, tone = 'error' }: { message: string; tone?: 'error' | 'info' }) {
  return (
    <Text
      accessibilityRole={tone === 'error' ? 'alert' : undefined}
      accessibilityLiveRegion="polite"
      style={[styles.base, tone === 'error' ? styles.error : styles.info]}
    >
      {message}
    </Text>
  );
}

const styles = StyleSheet.create({
  base: { ...typography.small, padding: spacing.md, borderRadius: radius.md, overflow: 'hidden' },
  error: { color: colors.danger, backgroundColor: 'rgba(181, 84, 60, 0.1)' },
  info: { color: colors.accentDark, backgroundColor: colors.accentSoft },
});
