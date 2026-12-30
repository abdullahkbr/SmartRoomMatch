import { useFocusEffect } from '@react-navigation/native';
import { useCallback, useMemo, useState, type ReactElement } from 'react';
import { ActivityIndicator, FlatList, Pressable, RefreshControl, StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { useCart } from '../cart';
import { cartMessage } from '../cart/messages';
import { Banner, Button, ProductImage, StateMessage } from '../components';
import { useFavorites } from '../favorites';
import { priceView, productImage, stockState, useProductList, type Offer, type Product } from '../products';
import { colors, radius, shadows, spacing, typography } from '../theme';
import type { TabScreenProps } from '../types/navigation';

type Notice = { text: string; tone: 'error' | 'info' };

/**
 * The customer's saved products, from their account (the server's list). Each one
 * shows its current price, any discount and stock, and can be opened, added to the
 * cart or removed. A product only leaves the list once the server confirms it.
 */
export function FavoritesScreen({ navigation }: TabScreenProps<'Favorites'>) {
  const favorites = useFavorites();
  const cart = useCart();
  const list = useProductList({});
  const [notice, setNotice] = useState<Notice | null>(null);
  const [refreshing, setRefreshing] = useState(false);

  // Coming back to the tab asks the server again, so a change made on another device shows up.
  const { refresh } = favorites;
  useFocusEffect(
    useCallback(() => {
      void refresh();
    }, [refresh]),
  );

  const byId = useMemo(() => new Map(list.products.map((p) => [p.id, p])), [list.products]);
  // Newest saved first. Saved products the shop no longer lists (hidden or removed) are counted separately.
  const saved = useMemo(() => [...favorites.ids].reverse(), [favorites.ids]);
  const shown = useMemo(() => saved.map((id) => byId.get(id)).filter((p): p is Product => p !== undefined), [saved, byId]);
  const missing = useMemo(() => (list.status === 'ready' ? saved.filter((id) => !byId.has(id)) : []), [saved, byId, list.status]);

  const open = useCallback((productId: number) => navigation.navigate('ProductDetail', { productId }), [navigation]);

  const remove = useCallback(
    async (productId: number) => {
      const result = await favorites.toggle(productId);
      if (result.ok) setNotice({ text: 'Removed from your favorites.', tone: 'info' });
      else if (result.reason !== 'busy') setNotice({ text: result.message, tone: 'error' });
    },
    [favorites],
  );

  const removeUnavailable = async () => {
    for (const id of missing) {
      const result = await favorites.toggle(id);
      if (!result.ok && result.reason !== 'busy') return setNotice({ text: result.message, tone: 'error' });
    }
    setNotice({ text: 'Removed the products that are no longer available.', tone: 'info' });
  };

  const onRefresh = async () => {
    setRefreshing(true);
    list.refresh();
    await favorites.refresh();
    setRefreshing(false);
  };

  let empty: ReactElement | undefined;
  if (favorites.status === 'loading') {
    empty = <ActivityIndicator size="large" color={colors.accent} style={styles.loading} accessibilityLabel="Loading your favorites" />;
  } else if (favorites.status === 'error') {
    empty = <StateMessage icon="cloud-offline-outline" title="Could not load your favorites" message={favorites.error ?? undefined} action={{ title: 'Try again', onPress: () => void favorites.refresh() }} />;
  } else if (saved.length === 0) {
    empty = <StateMessage icon="heart-outline" title="No favorites yet" message="Tap the heart on a product to keep it here." action={{ title: 'Browse the shop', onPress: () => navigation.navigate('Shop') }} />;
  } else if (list.status === 'loading') {
    empty = <ActivityIndicator size="large" color={colors.accent} style={styles.loading} accessibilityLabel="Loading products" />;
  } else if (list.status === 'error' && shown.length === 0) {
    empty = <StateMessage icon="cloud-offline-outline" title="Could not load your products" message={list.error ?? undefined} action={{ title: 'Try again', onPress: list.retry }} />;
  } else if (shown.length === 0) {
    empty = <StateMessage icon="alert-circle-outline" title="Your saved products are no longer available" message="They may have been removed from the shop." action={missing.length ? { title: 'Remove them', onPress: () => void removeUnavailable() } : undefined} />;
  }

  const header = (
    <View style={styles.banners}>
      {favorites.stale && favorites.error ? <Banner message={`Showing your last saved list. ${favorites.error}`} /> : null}
      {notice ? <Banner tone={notice.tone} message={notice.text} /> : null}
      {missing.length && shown.length ? (
        <View style={styles.missing}>
          <Text style={styles.missingText}>
            {missing.length === 1 ? '1 saved product is' : `${missing.length} saved products are`} no longer available.
          </Text>
          <Button title="Remove" variant="outline" onPress={() => void removeUnavailable()} />
        </View>
      ) : null}
    </View>
  );

  return (
    <SafeAreaView style={styles.root} edges={['left', 'right']}>
      <FlatList
        data={empty ? [] : shown}
        keyExtractor={(p) => String(p.id)}
        renderItem={({ item }) => (
          <FavoriteRow
            product={item}
            offer={list.offers.get(item.id)}
            removing={favorites.isPending(item.id)}
            onOpen={open}
            onRemove={(id) => void remove(id)}
            onAddToCart={(p) => setNotice(addMessage(p, cart.add(p, 1)))}
            cartReady={cart.ready}
          />
        )}
        ListHeaderComponent={header}
        ListEmptyComponent={empty}
        contentContainerStyle={styles.content}
        ItemSeparatorComponent={Separator}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={() => void onRefresh()} colors={[colors.accent]} tintColor={colors.accent} />}
      />
    </SafeAreaView>
  );
}

const addMessage = (product: Product, result: Parameters<typeof cartMessage>[0]): Notice => {
  const m = cartMessage(result);
  return { tone: m.tone, text: `${product.name}: ${m.text}` };
};

const Separator = () => <View style={styles.separator} />;

interface RowProps {
  product: Product;
  offer?: Offer | null;
  removing: boolean;
  cartReady: boolean;
  onOpen: (productId: number) => void;
  onRemove: (productId: number) => void;
  onAddToCart: (product: Product) => void;
}

function FavoriteRow({ product, offer, removing, cartReady, onOpen, onRemove, onAddToCart }: RowProps) {
  const price = priceView(product, offer);
  const stock = stockState(product.stock);
  const stockColor = stock.kind === 'in' ? colors.success : stock.kind === 'low' ? colors.danger : colors.textMuted;
  return (
    <View style={styles.card}>
      <Pressable
        onPress={() => onOpen(product.id)}
        accessibilityRole="button"
        accessibilityLabel={`${product.name}, ${price.current}${price.badge ? `, ${price.badge}` : ''}, ${stock.label}. Open`}
        style={({ pressed }) => [styles.top, pressed && styles.pressed]}
      >
        <View>
          <ProductImage uri={productImage(product.image_url)} label={product.name} style={[styles.image, !stock.inStock && styles.dim]} />
          {price.badge ? (
            <View style={styles.badge}>
              <Text style={styles.badgeText}>{price.badge}</Text>
            </View>
          ) : null}
        </View>
        <View style={styles.info}>
          <Text style={styles.name} numberOfLines={2}>
            {product.name}
          </Text>
          <View style={styles.priceRow}>
            <Text style={styles.price}>{price.current}</Text>
            {price.original ? <Text style={styles.was}>{price.original}</Text> : null}
          </View>
          <Text style={[styles.stock, { color: stockColor }]}>{stock.label}</Text>
        </View>
      </Pressable>
      <View style={styles.actions}>
        <Button title={stock.inStock ? 'Add to cart' : 'Out of stock'} onPress={() => onAddToCart(product)} disabled={!stock.inStock || !cartReady} style={styles.action} accessibilityLabel={stock.inStock ? `Add ${product.name} to cart` : 'Out of stock'} />
        <Button title="Remove" variant="outline" onPress={() => onRemove(product.id)} loading={removing} style={styles.action} accessibilityLabel={`Remove ${product.name} from favorites`} />
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: colors.background },
  content: { padding: spacing.lg, flexGrow: 1 },
  loading: { marginTop: spacing.xxl },
  banners: { gap: spacing.md, marginBottom: spacing.md },
  missing: { gap: spacing.sm },
  missingText: { ...typography.small, color: colors.textSecondary },
  separator: { height: spacing.md },
  card: { backgroundColor: colors.surface, borderRadius: radius.lg, padding: spacing.md, gap: spacing.md, ...shadows.card },
  top: { flexDirection: 'row', gap: spacing.md },
  pressed: { opacity: 0.85 },
  image: { width: 96, height: 96, borderRadius: radius.md, backgroundColor: colors.sand },
  dim: { opacity: 0.55 },
  badge: { position: 'absolute', top: spacing.xs, left: spacing.xs, backgroundColor: colors.danger, borderRadius: radius.sm, paddingHorizontal: spacing.sm, paddingVertical: 2 },
  badgeText: { ...typography.caption, color: colors.onAccent },
  info: { flex: 1, gap: spacing.xs },
  name: { ...typography.subheading, color: colors.text },
  priceRow: { flexDirection: 'row', alignItems: 'baseline', flexWrap: 'wrap', columnGap: spacing.sm },
  price: { ...typography.subheading, color: colors.accentDark },
  was: { ...typography.caption, color: colors.textMuted, textDecorationLine: 'line-through' },
  stock: { ...typography.caption },
  actions: { flexDirection: 'row', gap: spacing.md },
  action: { flex: 1, paddingHorizontal: spacing.md },
});
