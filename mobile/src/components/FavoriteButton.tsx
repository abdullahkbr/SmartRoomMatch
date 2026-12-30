import { Ionicons } from '@expo/vector-icons';
import { ActivityIndicator, Alert, Pressable, StyleSheet } from 'react-native';

import { useFavorites } from '../favorites';
import { colors, radius, shadows } from '../theme';

interface FavoriteButtonProps {
  productId: number;
  productName: string;
  /** Called with the reason when the server did not confirm the change. Defaults to an alert. */
  onError?: (message: string) => void;
  /** A round button for lying over a picture (cards); default is the same, sized for the detail screen. */
  size?: number;
}

/**
 * A heart for one product. It fills only after the server confirms the change
 * (a spinner shows while it saves), and it cannot be pressed until the list is known.
 */
export function FavoriteButton({ productId, productName, onError, size = 36 }: FavoriteButtonProps) {
  const favorites = useFavorites();
  const on = favorites.isFavorite(productId);
  const busy = favorites.isPending(productId);
  const disabled = !favorites.ready || busy;

  const press = async () => {
    const result = await favorites.toggle(productId);
    if (!result.ok && result.reason !== 'busy') (onError ?? ((m: string) => Alert.alert('Favorites', m)))(result.message);
  };

  return (
    <Pressable
      onPress={() => void press()}
      disabled={disabled}
      hitSlop={6}
      accessibilityRole="button"
      accessibilityLabel={on ? `Remove ${productName} from favorites` : `Add ${productName} to favorites`}
      accessibilityState={{ selected: on, disabled, busy }}
      style={({ pressed }) => [styles.base, { width: size, height: size, borderRadius: size / 2 }, pressed && styles.pressed, !favorites.ready && styles.inactive]}
    >
      {busy ? <ActivityIndicator size="small" color={colors.danger} /> : <Ionicons name={on ? 'heart' : 'heart-outline'} size={size * 0.56} color={on ? colors.danger : colors.textSecondary} />}
    </Pressable>
  );
}

const styles = StyleSheet.create({
  base: { alignItems: 'center', justifyContent: 'center', backgroundColor: colors.surface, borderRadius: radius.pill, ...shadows.card },
  pressed: { opacity: 0.8 },
  inactive: { opacity: 0.5 },
});
