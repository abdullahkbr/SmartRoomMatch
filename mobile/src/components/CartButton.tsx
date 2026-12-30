import { Ionicons } from '@expo/vector-icons';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { colors, MIN_TOUCH, radius, shadows, typography } from '../theme';

interface CartButtonProps {
  /** Units in the cart; the badge shows when above zero. */
  count?: number;
  /**
   * Opens the cart. Left out until the Cart screen exists: the button is then
   * shown but inert (and read as "not available yet") instead of going nowhere.
   */
  onPress?: () => void;
}

/** The bag icon with a badge-ready corner. */
export function CartButton({ count = 0, onPress }: CartButtonProps) {
  const enabled = !!onPress;
  return (
    <Pressable
      onPress={onPress}
      disabled={!enabled}
      accessibilityRole="button"
      accessibilityLabel={enabled ? `Cart, ${count} ${count === 1 ? 'item' : 'items'}` : 'Cart, coming soon'}
      accessibilityState={{ disabled: !enabled }}
      style={({ pressed }) => [styles.button, !enabled && styles.inert, pressed && styles.pressed]}
    >
      <Ionicons name="bag-handle-outline" size={22} color={colors.ink} />
      {count > 0 ? (
        <View style={styles.badge}>
          <Text style={styles.badgeText}>{count > 99 ? '99+' : count}</Text>
        </View>
      ) : null}
    </Pressable>
  );
}

const styles = StyleSheet.create({
  button: { width: MIN_TOUCH, height: MIN_TOUCH, borderRadius: radius.pill, backgroundColor: colors.surface, alignItems: 'center', justifyContent: 'center', ...shadows.card },
  inert: { opacity: 0.6 },
  pressed: { opacity: 0.8 },
  badge: { position: 'absolute', top: 4, right: 2, minWidth: 18, height: 18, borderRadius: 9, paddingHorizontal: 4, backgroundColor: colors.brass, alignItems: 'center', justifyContent: 'center' },
  badgeText: { ...typography.caption, fontSize: 10, lineHeight: 12, color: colors.onAccent },
});
