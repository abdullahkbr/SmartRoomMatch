import { ScrollView, StyleSheet } from 'react-native';
import { Pressable, Text } from 'react-native';

import { colors, MIN_TOUCH, radius, spacing, typography } from '../theme';

interface CategoryChipsProps {
  categories: string[];
  /** The chosen room, or null for all. */
  selected: string | null;
  onSelect: (category: string | null) => void;
}

/** "All" plus one chip per room the catalogue has, scrolling sideways. */
export function CategoryChips({ categories, selected, onSelect }: CategoryChipsProps) {
  const items: { key: string; label: string; value: string | null }[] = [
    { key: '__all', label: 'All', value: null },
    ...categories.map((c) => ({ key: c, label: c, value: c })),
  ];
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
            accessibilityLabel={item.value ? `Show ${item.label}` : 'Show all rooms'}
            style={[styles.chip, active && styles.chipActive]}
          >
            <Text style={[styles.label, active && styles.labelActive]}>{item.label}</Text>
          </Pressable>
        );
      })}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  row: { gap: spacing.sm, paddingHorizontal: spacing.lg },
  chip: { minHeight: MIN_TOUCH - 8, justifyContent: 'center', paddingHorizontal: spacing.lg, borderRadius: radius.pill, borderWidth: 1, borderColor: colors.borderStrong, backgroundColor: colors.surface },
  chipActive: { backgroundColor: colors.accent, borderColor: colors.accent },
  label: { ...typography.small, color: colors.text },
  labelActive: { color: colors.onAccent, fontWeight: '600' },
});
