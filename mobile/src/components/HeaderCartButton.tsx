import { StyleSheet, View } from 'react-native';

import { useCart } from '../cart';
import { spacing } from '../theme';
import { CartButton } from './CartButton';

/** The cart icon for a navigator header, with the live count. */
export function HeaderCartButton({ onPress }: { onPress: () => void }) {
  const { units } = useCart();
  return (
    <View style={styles.wrap}>
      <CartButton count={units} onPress={onPress} />
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { marginRight: spacing.md, transform: [{ scale: 0.85 }] },
});
