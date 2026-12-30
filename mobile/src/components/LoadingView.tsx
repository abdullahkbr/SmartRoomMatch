import { ActivityIndicator, StyleSheet, Text, View } from 'react-native';

import { colors, spacing, typography } from '../theme';

/** A full-screen "one moment": used while the stored sign-in is being checked at launch. */
export function LoadingView({ label = 'Loading…' }: { label?: string }) {
  return (
    <View style={styles.root} accessibilityLiveRegion="polite">
      <Text style={styles.brand}>RoomFit</Text>
      <ActivityIndicator size="large" color={colors.accent} />
      <Text style={styles.label}>{label}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, alignItems: 'center', justifyContent: 'center', gap: spacing.lg, backgroundColor: colors.background },
  brand: { ...typography.title, color: colors.accentDark },
  label: { ...typography.small, color: colors.textSecondary },
});
