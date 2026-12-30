import { memo } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { productImage } from '../products/instance';
import { priceView, stockState, type StockKind } from '../products/view';
import type { Offer, Product } from '../products/types';
import { colors, radius, shadows, spacing, typography } from '../theme';
import { FavoriteButton } from './FavoriteButton';
import { ProductImage } from './ProductImage';

interface ProductCardProps {
  product: Product;
  offer?: Offer | null;
  width: number;
  onPress: (productId: number) => void;
}

const STOCK_COLOR: Record<StockKind, string> = {
  in: colors.success,
  low: colors.danger,
  out: colors.textMuted,
  unknown: colors.textMuted,
};

/** One product in the grid: picture, name, price (with the discount when there is one) and stock. */
export const ProductCard = memo(function ProductCard({ product, offer, width, onPress }: ProductCardProps) {
  const price = priceView(product, offer);
  const stock = stockState(product.stock);
  return (
    <Pressable
      onPress={() => onPress(product.id)}
      accessibilityRole="button"
      accessibilityLabel={`${product.name}, ${price.current}${price.badge ? `, ${price.badge}` : ''}, ${stock.label}`}
      style={({ pressed }) => [styles.card, { width }, pressed && styles.pressed]}
    >
      <View>
        <ProductImage uri={productImage(product.image_url)} label={product.name} style={[styles.image, !stock.inStock && styles.dim]} />
        <View style={styles.heart}>
          <FavoriteButton productId={product.id} productName={product.name} size={32} />
        </View>
        {price.badge ? (
          <View style={styles.badge}>
            <Text style={styles.badgeText}>{price.badge}</Text>
          </View>
        ) : null}
      </View>
      <View style={styles.body}>
        <Text style={styles.name} numberOfLines={2}>
          {product.name}
        </Text>
        <View style={styles.priceRow}>
          <Text style={styles.price}>{price.current}</Text>
          {price.original ? <Text style={styles.was}>{price.original}</Text> : null}
        </View>
        <Text style={[styles.stock, { color: STOCK_COLOR[stock.kind] }]} numberOfLines={1}>
          {stock.label}
        </Text>
      </View>
    </Pressable>
  );
});

const styles = StyleSheet.create({
  card: { backgroundColor: colors.surface, borderRadius: radius.lg, overflow: 'hidden', ...shadows.card },
  pressed: { opacity: 0.85 },
  image: { width: '100%', aspectRatio: 1, backgroundColor: colors.sand },
  dim: { opacity: 0.55 },
  badge: { position: 'absolute', top: spacing.sm, left: spacing.sm, backgroundColor: colors.danger, borderRadius: radius.sm, paddingHorizontal: spacing.sm, paddingVertical: 2 },
  heart: { position: 'absolute', top: spacing.sm, right: spacing.sm },
  badgeText: { ...typography.caption, color: colors.onAccent },
  body: { padding: spacing.md, gap: spacing.xs },
  name: { ...typography.small, color: colors.text, minHeight: 40 },
  priceRow: { flexDirection: 'row', alignItems: 'baseline', flexWrap: 'wrap', columnGap: spacing.sm },
  price: { ...typography.subheading, color: colors.accentDark },
  was: { ...typography.caption, color: colors.textMuted, textDecorationLine: 'line-through' },
  stock: { ...typography.caption },
});
