import { Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';

import type { ColorOption } from '../colors';
import { colors, MIN_TOUCH, radius, spacing, typography } from '../theme';

interface ColorChipsProps {
  options: ColorOption[];
  /** The chosen colour, or null for any. */
  selected: string | null;
  onSelect: (value: string | null) => void;
}

/**
 * "Any colour" plus one chip per colour the catalogue has, each with its swatch. A single colour is not a choice,
 * so nothing is shown for it (as on the website), unless it is the one already chosen.
 */
export function ColorChips({ options, selected, onSelect }: ColorChipsProps) {
  const list = selected && !options.some((o) => o.value === selected) ? [...options, { value: selected, label: selected, hex: '#BBBBBB', count: 0 }] : options;
  if (list.length < 2 && !selected) return null;
  const items: { key: string; label: string; value: string | null; hex: string | null }[] = [{ key: '__any', label: 'Any colour', value: null, hex: null }, ...list.map((c) => ({ key: c.value, label: c.label, value: c.value, hex: c.hex }))];
  return (
    <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={styles.row} keyboardShouldPersistTaps="handled">
      {items.map((item) => {
        const active = item.value === selected;
        return (
          <Pressable
            key={item.key}
            onPress={() => onSelect(item.value)}
            accessibilityRole="button"
            accessibilityState={{ selected: active }}
            accessibilityLabel={item.value ? `Prefer ${item.label} furniture` : 'Any colour'}
            style={[styles.chip, active && styles.chipActive]}
          >
            {item.hex ? <View style={[styles.swatch, { backgroundColor: item.hex }]} /> : null}
            <Text style={[styles.label, active && styles.labelActive]}>{item.label}</Text>
          </Pressable>
        );
      })}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  row: { gap: spacing.sm, paddingVertical: spacing.xs },
  chip: { minHeight: MIN_TOUCH - 8, flexDirection: 'row', alignItems: 'center', gap: spacing.sm, paddingHorizontal: spacing.md, borderRadius: radius.pill, borderWidth: 1, borderColor: colors.borderStrong, backgroundColor: colors.surface },
  chipActive: { backgroundColor: colors.accent, borderColor: colors.accent },
  swatch: { width: 14, height: 14, borderRadius: 7, borderWidth: 1, borderColor: colors.borderStrong },
  label: { ...typography.small, color: colors.text },
  labelActive: { color: colors.onAccent, fontWeight: '600' },
});
