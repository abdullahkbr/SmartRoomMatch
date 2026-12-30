import { useMemo } from 'react';
import { RefreshControl, ScrollView, StyleSheet, Text, useWindowDimensions, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { useAuth } from '../auth';
import { useCart } from '../cart';
import { Banner, Button, CartButton, ConnectionStatus, HeroBanner, PendingPaymentBanner, ProductCard, PromoCard, RoomCard, SectionHeader, StateMessage } from '../components';
import { HERO_IMAGE, roomLook, SCAN_PROMO_IMAGE, sortRooms } from '../home/rooms';
import { discountedProducts, firstName, latestProducts, productImage, useCategories, useProductList } from '../products';
import { colors, spacing, typography } from '../theme';
import type { TabScreenProps } from '../types/navigation';

const ROW_LIMIT = 8;
/** On tablets and wide phones the content stops growing and is centred. */
const MAX_CONTENT = 720;

const clamp = (n: number, lo: number, hi: number) => Math.max(lo, Math.min(hi, n));

/** The first screen: header, hero, rooms, live offers, newest products and the scanner. */
export function HomeScreen({ navigation }: TabScreenProps<'Home'>) {
  const { width: windowWidth } = useWindowDimensions();
  const { customer } = useAuth();
  const { units } = useCart();
  const rawCategories = useCategories();
  const list = useProductList({});

  const contentWidth = Math.min(windowWidth, MAX_CONTENT);
  const inner = contentWidth - spacing.lg * 2;
  const heroHeight = clamp(Math.round(inner * 1.05), 300, 460);
  const roomWidth = clamp(Math.round(inner * 0.44), 138, 200);
  const roomHeight = Math.round(roomWidth * 1.3);
  const cardWidth = clamp(Math.round(inner * 0.46), 148, 210);
  const promoHeight = clamp(Math.round(inner * 0.62), 200, 300);

  const name = firstName(customer?.name);
  const rooms = useMemo(() => sortRooms(rawCategories), [rawCategories]);
  const deals = useMemo(() => discountedProducts(list.products, list.offers, ROW_LIMIT), [list.products, list.offers]);
  const latest = useMemo(() => latestProducts(list.products, ROW_LIMIT), [list.products]);

  const openProduct = (productId: number) => navigation.navigate('ProductDetail', { productId });
  const openShop = (category?: string) => navigation.navigate('Shop', category ? { category, nonce: Date.now() } : { nonce: Date.now() });

  const productRow = (items: typeof latest) => (
    <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={styles.rail} decelerationRate="fast" snapToInterval={cardWidth + spacing.md}>
      {items.map((p) => (
        <ProductCard key={p.id} product={p} offer={list.offers.get(p.id)} width={cardWidth} onPress={openProduct} />
      ))}
    </ScrollView>
  );

  return (
    <SafeAreaView style={styles.root} edges={['top', 'left', 'right']}>
      <ScrollView
        contentContainerStyle={styles.scroll}
        showsVerticalScrollIndicator={false}
        refreshControl={<RefreshControl refreshing={list.refreshing} onRefresh={list.refresh} colors={[colors.accent]} tintColor={colors.accent} />}
      >
        <View style={[styles.column, { width: contentWidth }]}>
          {/* Header */}
          <View style={styles.header}>
            <View style={styles.brandBlock}>
              <Text style={styles.brand}>RoomFit</Text>
              <Text style={styles.greeting} numberOfLines={1}>
                {name ? `Hello, ${name}` : 'Welcome'}
              </Text>
            </View>
            <CartButton count={units} onPress={() => navigation.navigate('Cart')} />
          </View>

          <View style={[styles.padded, styles.stack]}>
            <PendingPaymentBanner />
            <HeroBanner uri={productImage(HERO_IMAGE)} height={heroHeight} onShop={() => openShop()} />
          </View>

          {/* Shop by room */}
          {rooms.length ? (
            <View style={styles.section}>
              <View style={styles.padded}>
                <SectionHeader title="Shop by room" subtitle="Start with the room you are furnishing" />
              </View>
              <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={styles.rail} decelerationRate="fast" snapToInterval={roomWidth + spacing.md}>
                {rooms.map((room) => (
                  <RoomCard key={room} room={room} look={roomLook(room, list.products)} width={roomWidth} height={roomHeight} onPress={openShop} />
                ))}
              </ScrollView>
            </View>
          ) : null}

          {list.status === 'loading' ? <Text style={[styles.note, styles.padded]}>Loading products…</Text> : null}
          {list.status === 'error' ? (
            <View style={styles.padded}>
              <StateMessage icon="cloud-offline-outline" title="Could not load products" message={list.error ?? undefined} action={{ title: 'Try again', onPress: list.retry }} />
            </View>
          ) : null}
          {list.status === 'ready' && list.error ? (
            <View style={styles.padded}>
              <Banner message={`Could not refresh: ${list.error}`} />
            </View>
          ) : null}

          {/* Offers: only when the backend reports real active discounts */}
          {deals.length ? (
            <View style={styles.section}>
              <View style={styles.padded}>
                <SectionHeader title="Offers" subtitle="Discounts available right now" />
              </View>
              {productRow(deals)}
            </View>
          ) : null}

          {/* Latest additions */}
          {latest.length ? (
            <View style={styles.section}>
              <View style={styles.padded}>
                <SectionHeader title="Latest additions" subtitle="Newest pieces in stock" action={{ label: 'See all', onPress: () => openShop() }} />
              </View>
              {productRow(latest)}
            </View>
          ) : null}

          {/* Scanner */}
          <View style={styles.padded}>
            <PromoCard
              uri={productImage(SCAN_PROMO_IMAGE)}
              height={promoHeight}
              eyebrow="Room scanner"
              title="Scan your room"
              copy="Photograph your room and place furniture in a 3D view of it."
              action="Open the scanner"
              onPress={() => navigation.navigate('Scanner')}
            />
          </View>

          {/* Development tools from earlier tasks, kept but kept quiet. */}
          <View style={[styles.padded, styles.tools]}>
            <Button title="Open the room viewer (placeholder)" variant="outline" onPress={() => navigation.navigate('RoomViewer')} />
            <ConnectionStatus />
          </View>
        </View>
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: colors.sand },
  scroll: { alignItems: 'center', paddingBottom: spacing.xxl },
  column: { gap: spacing.xl },
  padded: { paddingHorizontal: spacing.lg },
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: spacing.lg, paddingTop: spacing.sm },
  brandBlock: { flex: 1, gap: 2 },
  brand: { ...typography.display, color: colors.accentDark },
  greeting: { ...typography.small, color: colors.inkSoft },
  stack: { gap: spacing.md },
  section: { gap: spacing.md },
  rail: { gap: spacing.md, paddingHorizontal: spacing.lg, paddingVertical: spacing.sm },
  note: { ...typography.small, color: colors.inkSoft },
  tools: { gap: spacing.md },
});
