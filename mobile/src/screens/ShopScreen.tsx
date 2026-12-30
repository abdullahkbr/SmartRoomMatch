import { Ionicons } from '@expo/vector-icons';
import { useCallback, useEffect, useState, type ReactElement } from 'react';
import { ActivityIndicator, FlatList, Pressable, RefreshControl, StyleSheet, Text, TextInput, useWindowDimensions, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { Banner, CategoryChips, ProductCard, StateMessage } from '../components';
import { normalizeQuery, useCategories, useProductList, type Product } from '../products';
import { colors, MIN_TOUCH, radius, spacing, typography } from '../theme';
import type { TabScreenProps } from '../types/navigation';

const COLUMNS = 2;
const SEARCH_DELAY_MS = 400;

/** The catalogue: search, room filter and a two-column grid of products. */
export function ShopScreen({ navigation, route }: TabScreenProps<'Shop'>) {
  const { width } = useWindowDimensions();
  const [category, setCategory] = useState<string | null>(route.params?.category ?? null);
  const [text, setText] = useState('');
  const [search, setSearch] = useState('');
  const categories = useCategories();
  const list = useProductList({ category, q: search });

  // Home's room shortcuts arrive as route params.
  useEffect(() => {
    if (route.params?.category !== undefined) setCategory(route.params.category);
  }, [route.params?.category, route.params?.nonce]);

  // Search runs a moment after typing stops, not on every key.
  useEffect(() => {
    const id = setTimeout(() => setSearch(normalizeQuery(text)), SEARCH_DELAY_MS);
    return () => clearTimeout(id);
  }, [text]);

  const gap = spacing.md;
  const cardWidth = Math.floor((width - spacing.lg * 2 - gap * (COLUMNS - 1)) / COLUMNS);
  const open = useCallback((productId: number) => navigation.navigate('ProductDetail', { productId }), [navigation]);
  const renderItem = useCallback(
    ({ item }: { item: Product }) => <ProductCard product={item} offer={list.offers.get(item.id)} width={cardWidth} onPress={open} />,
    [list.offers, cardWidth, open],
  );

  const filtering = category !== null || search !== '';
  const clearFilters = () => {
    setCategory(null);
    setText('');
    setSearch('');
  };

  let empty: ReactElement | undefined;
  if (list.status === 'loading') {
    empty = <ActivityIndicator size="large" color={colors.accent} style={styles.loading} accessibilityLabel="Loading products" />;
  } else if (list.status === 'error') {
    empty = <StateMessage icon="cloud-offline-outline" title="Could not load products" message={list.error ?? undefined} action={{ title: 'Try again', onPress: list.retry }} />;
  } else if (list.products.length === 0) {
    empty = filtering ? (
      <StateMessage icon="search-outline" title="No products found" message="Try different words, or another room." action={{ title: 'Clear search and filter', onPress: clearFilters }} />
    ) : (
      <StateMessage icon="storefront-outline" title="The shop is empty" message="There are no products to show right now." />
    );
  }

  return (
    <SafeAreaView style={styles.root} edges={['left', 'right']}>
      <View style={styles.search}>
        <Ionicons name="search" size={20} color={colors.textMuted} />
        <TextInput
          value={text}
          onChangeText={setText}
          placeholder="Search sofas, beds, tables…"
          placeholderTextColor={colors.textMuted}
          style={styles.input}
          returnKeyType="search"
          autoCapitalize="none"
          autoCorrect={false}
          maxLength={80}
          accessibilityLabel="Search products"
        />
        {text ? (
          <Pressable onPress={() => setText('')} accessibilityRole="button" accessibilityLabel="Clear search" hitSlop={12}>
            <Ionicons name="close-circle" size={20} color={colors.textMuted} />
          </Pressable>
        ) : null}
      </View>
      <View style={styles.chips}>
        <CategoryChips categories={categories} selected={category} onSelect={setCategory} />
      </View>
      {list.status === 'ready' && list.error ? (
        <View style={styles.banner}>
          <Banner message={`Could not refresh: ${list.error}`} />
        </View>
      ) : null}
      <FlatList
        data={list.status === 'ready' ? list.products : []}
        keyExtractor={(p) => String(p.id)}
        renderItem={renderItem}
        numColumns={COLUMNS}
        columnWrapperStyle={{ gap }}
        contentContainerStyle={styles.content}
        ItemSeparatorComponent={Separator}
        ListEmptyComponent={empty}
        keyboardShouldPersistTaps="handled"
        keyboardDismissMode="on-drag"
        initialNumToRender={8}
        windowSize={7}
        refreshControl={<RefreshControl refreshing={list.refreshing} onRefresh={list.refresh} colors={[colors.accent]} tintColor={colors.accent} />}
        ListHeaderComponent={
          list.status === 'ready' && list.products.length ? (
            <Text style={styles.count}>
              {list.products.length} {list.products.length === 1 ? 'product' : 'products'}
              {category ? ` in ${category}` : ''}
            </Text>
          ) : undefined
        }
      />
    </SafeAreaView>
  );
}

const Separator = () => <View style={{ height: spacing.md }} />;

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: colors.background },
  search: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm, minHeight: MIN_TOUCH, marginHorizontal: spacing.lg, marginTop: spacing.md, paddingHorizontal: spacing.md, borderRadius: radius.md, borderWidth: 1, borderColor: colors.borderStrong, backgroundColor: colors.surface },
  input: { ...typography.body, flex: 1, color: colors.text, paddingVertical: spacing.sm },
  chips: { paddingVertical: spacing.md },
  banner: { paddingHorizontal: spacing.lg, paddingBottom: spacing.sm },
  content: { paddingHorizontal: spacing.lg, paddingBottom: spacing.xxl, flexGrow: 1 },
  count: { ...typography.caption, color: colors.textSecondary, marginBottom: spacing.sm },
  loading: { marginTop: spacing.xxl },
});
