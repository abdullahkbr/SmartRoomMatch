import { useEffect, useState } from 'react';
import { ActivityIndicator, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { cartMessage } from '../cart/messages';
import { useCart } from '../cart';
import { useFavorites } from '../favorites';
import { Banner, Button, HeaderCartButton, ProductImage, StateMessage } from '../components';
import { describe, modelCredit, priceView, productImage, specRows, stockState, useProduct } from '../products';
import { colors, radius, spacing, typography } from '../theme';
import type { RootStackScreenProps } from '../types/navigation';

/** One product: picture, price (with any discount), stock, description and the recorded specifications. */
export function ProductDetailScreen({ navigation, route }: RootStackScreenProps<'ProductDetail'>) {
  const { productId } = route.params;
  const { product, offer, status, error, retry } = useProduct(productId);
  const cart = useCart();
  const favorites = useFavorites();
  const [feedback, setFeedback] = useState<{ text: string; tone: 'error' | 'info' } | null>(null);

  useEffect(() => {
    navigation.setOptions({
      ...(product ? { title: product.name } : {}),
      headerRight: () => <HeaderCartButton onPress={() => navigation.navigate('Cart')} />,
    });
  }, [navigation, product]);

  const inCart = cart.lines.find((l) => l.productId === productId)?.quantity ?? 0;
  const addToCart = () => {
    if (!product) return;
    setFeedback(cartMessage(cart.add(product, 1)));
  };

  const toggleFavorite = async () => {
    if (!product) return;
    const result = await favorites.toggle(product.id);
    if (result.ok) setFeedback({ text: result.favorite ? 'Saved to your favorites.' : 'Removed from your favorites.', tone: 'info' });
    else if (result.reason !== 'busy') setFeedback({ text: result.message, tone: 'error' });
  };

  if (!product) {
    return (
      <SafeAreaView style={styles.root} edges={['left', 'right', 'bottom']}>
        {status === 'loading' ? (
          <ActivityIndicator size="large" color={colors.accent} style={styles.loading} accessibilityLabel="Loading product" />
        ) : status === 'gone' ? (
          <StateMessage icon="alert-circle-outline" title="This product is no longer available" message="It may have been removed from the shop." action={{ title: 'Back to the shop', onPress: () => navigation.goBack() }} />
        ) : (
          <StateMessage icon="cloud-offline-outline" title="Could not load this product" message={error ?? undefined} action={{ title: 'Try again', onPress: retry }} />
        )}
      </SafeAreaView>
    );
  }

  const price = priceView(product, offer);
  const stock = stockState(product.stock);
  const credit = modelCredit(product);
  return (
    <SafeAreaView style={styles.root} edges={['left', 'right', 'bottom']}>
      <ScrollView contentContainerStyle={styles.content} refreshControl={<RefreshControl refreshing={false} onRefresh={retry} colors={[colors.accent]} tintColor={colors.accent} />}>
        <View>
          <ProductImage uri={productImage(product.image_url)} label={product.name} style={styles.image} />
          {price.badge ? (
            <View style={styles.badge}>
              <Text style={styles.badgeText}>{price.badge}</Text>
            </View>
          ) : null}
        </View>
        <View style={styles.body}>
          {error ? <Banner message={`Could not refresh: ${error}`} /> : null}
          {product.category ? <Text style={styles.category}>{product.category}</Text> : null}
          <Text style={styles.name} accessibilityRole="header">
            {product.name}
          </Text>
          <View style={styles.priceRow}>
            <Text style={styles.price}>{price.current}</Text>
            {price.original ? <Text style={styles.was}>{price.original}</Text> : null}
          </View>
          {price.saving ? <Text style={styles.saving}>{price.saving}</Text> : null}
          <Text style={[styles.stock, stock.kind === 'in' && { color: colors.success }, stock.kind === 'low' && { color: colors.danger }]}>{stock.label}</Text>

          <Button title={stock.inStock ? 'Add to cart' : 'Out of stock'} onPress={addToCart} disabled={!stock.inStock || !cart.ready} accessibilityLabel={stock.inStock ? `Add ${product.name} to cart` : 'Out of stock'} />
          <Button
            title={favorites.isFavorite(product.id) ? 'Saved to favorites' : 'Save to favorites'}
            variant="outline"
            onPress={() => void toggleFavorite()}
            disabled={!favorites.ready}
            loading={favorites.isPending(product.id)}
            accessibilityLabel={favorites.isFavorite(product.id) ? `Remove ${product.name} from favorites` : `Add ${product.name} to favorites`}
          />
          {feedback ? <Banner tone={feedback.tone} message={feedback.text} /> : null}
          {inCart > 0 ? (
            <View style={styles.inCart}>
              <Text style={styles.inCartText}>{inCart} in your cart</Text>
              <Button title="View cart" variant="outline" onPress={() => navigation.navigate('Cart')} />
            </View>
          ) : null}

          <Text style={styles.heading}>About this product</Text>
          <Text style={styles.description}>{describe(product)}</Text>

          <Text style={styles.heading}>Specifications</Text>
          <View style={styles.specs}>
            {specRows(product).map((row, i, all) => (
              <View key={row.label} style={[styles.specRow, i < all.length - 1 && styles.specDivider]}>
                <Text style={styles.specLabel}>{row.label}</Text>
                <Text style={styles.specValue}>{row.value}</Text>
              </View>
            ))}
          </View>
          {credit ? <Text style={styles.credit}>{credit}</Text> : null}
          <Button title="Back to the shop" variant="outline" onPress={() => navigation.goBack()} />
        </View>
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: colors.background },
  loading: { marginTop: spacing.xxl },
  content: { paddingBottom: spacing.xxl },
  image: { width: '100%', aspectRatio: 1 },
  badge: { position: 'absolute', top: spacing.md, left: spacing.md, backgroundColor: colors.danger, borderRadius: radius.sm, paddingHorizontal: spacing.md, paddingVertical: spacing.xs },
  badgeText: { ...typography.small, fontWeight: '700', color: colors.onAccent },
  body: { padding: spacing.lg, gap: spacing.sm },
  category: { ...typography.caption, color: colors.textSecondary, textTransform: 'uppercase', letterSpacing: 0.6 },
  name: { ...typography.title, color: colors.text },
  priceRow: { flexDirection: 'row', alignItems: 'baseline', flexWrap: 'wrap', columnGap: spacing.md },
  price: { ...typography.heading, color: colors.accentDark },
  was: { ...typography.body, color: colors.textMuted, textDecorationLine: 'line-through' },
  saving: { ...typography.small, color: colors.danger },
  stock: { ...typography.small, fontWeight: '600', color: colors.textMuted },
  heading: { ...typography.subheading, color: colors.text, marginTop: spacing.lg },
  description: { ...typography.body, color: colors.textSecondary },
  specs: { backgroundColor: colors.surface, borderRadius: radius.md, borderWidth: 1, borderColor: colors.border },
  specRow: { flexDirection: 'row', justifyContent: 'space-between', gap: spacing.lg, padding: spacing.md },
  specDivider: { borderBottomWidth: 1, borderBottomColor: colors.border },
  specLabel: { ...typography.small, color: colors.textSecondary },
  specValue: { ...typography.small, color: colors.text, flexShrink: 1, textAlign: 'right' },
  inCart: { gap: spacing.sm },
  inCartText: { ...typography.small, color: colors.textSecondary },
  credit: { ...typography.caption, color: colors.textMuted },
});
