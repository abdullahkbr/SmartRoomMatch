import type { ReactNode } from 'react';
import { StyleSheet, Text, View } from 'react-native';

import { colors, radius, spacing, typography } from '../theme';

interface ScreenPlaceholderProps {
  title: string;
  /** What this screen is for. */
  description: string;
  /** What will be built here, as a short list. */
  planned: readonly string[];
  children?: ReactNode;
}

/** The body of every screen that is not built yet, so nobody mistakes it for a finished feature. */
export function ScreenPlaceholder({ title, description, planned, children }: ScreenPlaceholderProps) {
  return (
    <View style={styles.card}>
      <Text style={styles.badge}>Placeholder</Text>
      <Text style={styles.title} accessibilityRole="header">
        {title}
      </Text>
      <Text style={styles.body}>{description}</Text>
      <Text style={styles.plannedTitle}>Planned here</Text>
      {planned.map((item) => (
        <Text key={item} style={styles.item}>
          {'•  '}
          {item}
        </Text>
      ))}
      {children}
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    backgroundColor: colors.surface,
    borderRadius: radius.lg,
    borderWidth: 1,
    borderColor: colors.border,
    padding: spacing.xl,
    gap: spacing.sm,
  },
  badge: {
    alignSelf: 'flex-start',
    ...typography.caption,
    color: colors.accentDark,
    backgroundColor: colors.accentSoft,
    paddingHorizontal: spacing.md,
    paddingVertical: spacing.xs,
    borderRadius: radius.pill,
    overflow: 'hidden',
  },
  title: { ...typography.title, color: colors.text },
  body: { ...typography.body, color: colors.textSecondary },
  plannedTitle: { ...typography.subheading, color: colors.text, marginTop: spacing.md },
  item: { ...typography.small, color: colors.textSecondary },
});
