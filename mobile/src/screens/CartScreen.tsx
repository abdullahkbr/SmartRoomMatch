import { useCallback, useEffect, useMemo, useState } from 'react';
import { ActivityIndicator, FlatList, Pressable, RefreshControl, StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { cartSubtotal, MAX_QTY, resolveLines, useCart, type ResolvedLine } from '../cart';
import { Banner, Button, PendingPaymentBanner, ProductImage, StateMessage } from '../components';
import { catalogue, describeLoadError, formatPrice, productImage, type Offer, type Product } from '../products';
import { colors, MIN_TOUCH, radius, shadows, spacing, typography } from '../theme';
import type { RootStackScreenProps } from '../types/navigation';

interface Live {
  status: 'loading' | 'ready' | 'error';
  products: ReadonlyMap<number, Product> | null;
  offers: ReadonlyMap<number, Offer>;
  error: string | null;
}

/** The cart: lines with live price and stock, quantity controls, remove, and the subtotal. */
export function CartScreen({ navigation }: RootStackScreenProps<'Cart'>) {
  const cart = useCart();
  const [live, setLive] = useState<Live>({ status: 'loading', products: null, offers: new Map(), error: null });
  const [refreshing, setRefreshing] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(
    async (force: boolean) => {
      try {
        const [list, offers] = await Promise.all([catalogue.products({}, { force }), catalogue.offers({ force })]);
        const products = new Map(list.map((p) => [p.id, p] as const));
        setLive({ status: 'ready', products, offers, error: null });
        const reduced = cart.refresh(products);
        setNotice(reduced.length ? 'Some quantities were lowered to the stock now available.' : null);
      } catch (e) {
        // Keep showing the saved cart: its figures are just unconfirmed.
        setLive((s) => ({ ...s, status: 'error', error: describeLoadError(e) }));
      }
    },
    [cart],
  );

  const ready = cart.ready;
  useEffect(() => {
    if (ready) void load(false);
    // Load when the cart becomes usable; not on every change to its lines.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready]);

  const rows = useMemo(() => resolveLines(cart.lines, live.products, live.offers), [cart.lines, live.products, live.offers]);
  const subtotal = cartSubtotal(rows);
  const blocked = rows.filter((r) => !r.available).length;

  const onRefresh = async () => {
    setRefreshing(true);
    await load(true);
    setRefreshing(false);
  };

  if (!ready) {
    return (
      <SafeAreaView style={styles.root} edges={['left', 'right', 'bottom']}>
        <ActivityIndicator size="large" color={colors.accent} style={styles.loading} accessibilityLabel="Loading your cart" />
      </SafeAreaView>
    );
  }

  const goShopping = () => navigation.navigate('Tabs', { screen: 'Shop' });
  const empty = (
    <StateMessage icon="bag-handle-outline" title="Your cart is empty" message="Add a piece you like and it will wait for you here." action={{ title: 'Start shopping', onPress: goShopping }} />
  );

  return (
    <SafeAreaView style={styles.root} edges={['left', 'right', 'bottom']}>
      <FlatList
        data={rows}
        keyExtractor={(r) => String(r.line.productId)}
        renderItem={({ item }) => <CartRow row={item} onOpen={() => navigation.navigate('ProductDetail', { productId: item.line.productId })} cart={cart} />}
        ItemSeparatorComponent={Separator}
        contentContainerStyle={styles.list}
        ListEmptyComponent={empty}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} colors={[colors.accent]} tintColor={colors.accent} />}
        ListHeaderComponent={
          <View style={styles.banners}>
            <PendingPaymentBanner />
            {cart.saveFailed ? <Banner message="Your cart could not be saved on this phone. It will be lost when the app closes." /> : null}
            {live.status === 'error' && cart.lines.length ? <Banner message={`Could not check current prices and stock: ${live.error ?? ''} The figures below may be out of date.`} /> : null}
            {notice ? <Banner tone="info" message={notice} /> : null}
            {blocked ? <Banner message={`${blocked === 1 ? 'One item is' : `${blocked} items are`} no longer available. Remove ${blocked === 1 ? 'it' : 'them'} to continue.`} /> : null}
          </View>
        }
        ListFooterComponent={
          rows.length ? (
            <View style={styles.summary}>
              <View style={styles.summaryRow}>
                <Text style={styles.summaryLabel}>Subtotal</Text>
                <Text style={styles.summaryValue}>{formatPrice(subtotal)}</Text>
              </View>
              <Text style={styles.summaryNote}>Pay by Cash on Delivery. The final total is confirmed by the server at checkout.</Text>
              <Button title="Checkout" onPress={() => navigation.navigate('Checkout')} disabled={blocked > 0 || subtotal <= 0} accessibilityLabel={blocked > 0 ? 'Checkout unavailable: remove unavailable items first' : 'Checkout'} />
            </View>
          ) : undefined
        }
      />
    </SafeAreaView>
  );
}

function CartRow({ row, onOpen, cart }: { row: ResolvedLine; onOpen: () => void; cart: ReturnType<typeof useCart> }) {
  const { line, display, available, limit } = row;
  const atLimit = available && line.quantity >= limit;
  const stock = row.product?.stock;
  return (
    <View style={[styles.row, !available && styles.rowDim]}>
      <Pressable onPress={onOpen} accessibilityRole="button" accessibilityLabel={`Open ${line.name}`} style={styles.top}>
        <ProductImage uri={productImage(row.product?.image_url ?? line.imagePath)} label={line.name} style={styles.thumb} />
        <View style={styles.info}>
          <Text style={styles.name} numberOfLines={2}>
            {line.name}
          </Text>
          <View style={styles.priceRow}>
            <Text style={styles.unit}>{formatPrice(row.unit)}</Text>
            {display.original ? <Text style={styles.was}>{display.original}</Text> : null}
            {display.badge ? <Text style={styles.badge}>{display.badge}</Text> : null}
          </View>
          <Text style={[styles.stock, !available && styles.stockBad]}>{available ? (row.product && row.product.stock <= 5 ? row.stockLabel : 'In stock') : row.stockLabel}</Text>
        </View>
      </Pressable>

      <View style={styles.controls}>
        {available ? (
          <View style={styles.stepper}>
            <StepButton label="Decrease quantity" glyph="−" disabled={line.quantity <= 1} onPress={() => cart.setQuantity(line.productId, line.quantity - 1, stock)} />
            <Text style={styles.qty} accessibilityLabel={`Quantity ${line.quantity}`}>
              {line.quantity}
            </Text>
            <StepButton label="Increase quantity" glyph="+" disabled={atLimit} onPress={() => cart.setQuantity(line.productId, line.quantity + 1, stock)} />
          </View>
        ) : (
          <View />
        )}
        <View style={styles.lineEnd}>
          {available ? <Text style={styles.subtotal}>{formatPrice(row.subtotal)}</Text> : null}
          <Pressable onPress={() => cart.remove(line.productId)} accessibilityRole="button" accessibilityLabel={`Remove ${line.name}`} hitSlop={8}>
            <Text style={styles.remove}>Remove</Text>
          </Pressable>
        </View>
      </View>
      {atLimit ? <Text style={styles.limit}>{limit >= MAX_QTY ? `Limit of ${MAX_QTY} per item reached.` : `That is all we have: ${limit} in stock.`}</Text> : null}
    </View>
  );
}

function StepButton({ glyph, label, disabled, onPress }: { glyph: string; label: string; disabled: boolean; onPress: () => void }) {
  return (
    <Pressable onPress={onPress} disabled={disabled} accessibilityRole="button" accessibilityLabel={label} accessibilityState={{ disabled }} style={[styles.step, disabled && styles.stepOff]}>
      <Text style={styles.stepGlyph}>{glyph}</Text>
    </Pressable>
  );
}

const Separator = () => <View style={{ height: spacing.md }} />;

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: colors.sand },
  loading: { marginTop: spacing.xxl },
  list: { padding: spacing.lg, paddingBottom: spacing.xxl, flexGrow: 1 },
  banners: { gap: spacing.sm, marginBottom: spacing.md },
  row: { backgroundColor: colors.surface, borderRadius: radius.lg, padding: spacing.md, gap: spacing.md, ...shadows.card },
  rowDim: { opacity: 0.75 },
  top: { flexDirection: 'row', gap: spacing.md },
  thumb: { width: 84, height: 84, borderRadius: radius.md, backgroundColor: colors.sand },
  info: { flex: 1, gap: spacing.xs },
  name: { ...typography.subheading, color: colors.ink },
  priceRow: { flexDirection: 'row', alignItems: 'baseline', flexWrap: 'wrap', columnGap: spacing.sm },
  unit: { ...typography.small, fontWeight: '600', color: colors.accentDark },
  was: { ...typography.caption, color: colors.textMuted, textDecorationLine: 'line-through' },
  badge: { ...typography.caption, color: colors.danger },
  stock: { ...typography.caption, color: colors.success },
  stockBad: { color: colors.danger },
  controls: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  stepper: { flexDirection: 'row', alignItems: 'center', borderRadius: radius.pill, borderWidth: 1, borderColor: colors.borderStrong },
  step: { width: MIN_TOUCH - 4, height: MIN_TOUCH - 4, alignItems: 'center', justifyContent: 'center' },
  stepOff: { opacity: 0.35 },
  stepGlyph: { ...typography.heading, color: colors.ink },
  qty: { ...typography.subheading, minWidth: 32, textAlign: 'center', color: colors.ink },
  lineEnd: { alignItems: 'flex-end', gap: spacing.xs },
  subtotal: { ...typography.subheading, color: colors.ink },
  remove: { ...typography.small, fontWeight: '600', color: colors.danger },
  limit: { ...typography.caption, color: colors.textSecondary },
  summary: { marginTop: spacing.lg, padding: spacing.lg, gap: spacing.sm, borderRadius: radius.lg, backgroundColor: colors.surface, ...shadows.card },
  summaryRow: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'baseline' },
  summaryLabel: { ...typography.subheading, color: colors.ink },
  summaryValue: { ...typography.display, color: colors.accentDark },
  summaryNote: { ...typography.caption, color: colors.textSecondary },
});
