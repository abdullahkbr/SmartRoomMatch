import { useState } from 'react';
import { Image, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { api } from '../api';
import { useCart } from '../cart';
import { cartMessage } from '../cart/messages';
import { Banner, Button, FavoriteButton, ProductImage, StateMessage } from '../components';
import { formatPrice, productImage } from '../products';
import { describeRoomSize, fitLabel, useScanSession, type Recommendation } from '../scanner';
import { colors, radius, shadows, spacing, typography } from '../theme';
import type { RootStackScreenProps } from '../types/navigation';

type Notice = { text: string; tone: 'error' | 'info' };
const FIT_COLOR = { good: colors.success, warn: colors.brass, bad: colors.danger } as const;

/** What the backend found in the photo and which catalogue pieces it suggests. Only what it sent is shown. */
export function ScanResultScreen({ navigation, route }: RootStackScreenProps<'ScanResult'>) {
  const { result, resultImageUri } = useScanSession();
  const cart = useCart();
  const [showProcessed, setShowProcessed] = useState(false);
  const [notice, setNotice] = useState<Notice | null>(null);

  // Only the scan this screen was opened for, and only for the customer who made it.
  if (!result || result.uploadId !== route.params.uploadId) {
    return (
      <SafeAreaView style={styles.root} edges={['left', 'right', 'bottom']}>
        <StateMessage icon="scan-outline" title="This analysis is no longer open" message="Scan results are not kept after you leave the app or sign out. Scan the room again." action={{ title: 'Back to the scanner', onPress: () => navigation.goBack() }} />
      </SafeAreaView>
    );
  }

  const processedUrl = result.processedPath ? api.url(result.processedPath) : null;
  const imageUri = showProcessed && processedUrl ? processedUrl : (resultImageUri ?? (result.originalPath ? api.url(result.originalPath) : null));
  const size = result.roomSpace ? describeRoomSize(result.roomSpace) : null;
  const addToCart = (r: Recommendation) => {
    const m = cartMessage(cart.add({ id: r.id, name: r.name, image_url: r.imageUrl, price: r.price, stock: r.stock }, 1));
    setNotice({ tone: m.tone, text: `${r.name}: ${m.text}` });
  };

  return (
    <SafeAreaView style={styles.root} edges={['left', 'right', 'bottom']}>
      <ScrollView contentContainerStyle={styles.content}>
        {imageUri ? <Image source={{ uri: imageUri }} style={styles.photo} resizeMode="contain" accessibilityLabel={showProcessed ? 'Your room with what the analysis found' : 'Your room photo'} /> : null}
        {processedUrl ? <Button title={showProcessed ? 'Show my photo' : 'Show what was detected'} variant="outline" onPress={() => setShowProcessed((v) => !v)} /> : null}

        {result.quality && result.quality.status !== 'ok' && result.quality.message ? <Banner tone="info" message={result.quality.message} /> : null}

        <View style={styles.card}>
          <Text style={styles.heading}>The room</Text>
          <Text style={styles.body}>{result.message || (result.markers.found ? `${result.markers.count} marker(s) found.` : 'No ArUco markers detected.')}</Text>
          {size ? <Text style={styles.strong}>{size}</Text> : null}
          {result.roomSpace?.guidance ? <Text style={styles.muted}>{result.roomSpace.guidance}</Text> : null}
          {result.roomSpace?.warnings.map((w) => (
            <Text key={w} style={styles.muted}>
              {w}
            </Text>
          ))}
        </View>

        {result.objects.length ? (
          <View style={styles.card}>
            <Text style={styles.heading}>Found in the photo</Text>
            <View style={styles.chips}>
              {result.objects.map((o, i) => (
                <View key={`${o.label}-${i}`} style={styles.chip}>
                  <Text style={styles.chipText}>
                    {o.label}
                    {o.confidence !== null && o.confidence >= 0 && o.confidence <= 1 ? ` ${Math.round(o.confidence * 100)}%` : ''}
                  </Text>
                </View>
              ))}
            </View>
          </View>
        ) : null}

        <Text style={styles.heading} accessibilityRole="header">
          Suggested furniture
        </Text>
        {notice ? <Banner tone={notice.tone} message={notice.text} /> : null}
        {result.recommendations.length === 0 ? (
          <StateMessage icon="search-outline" title="No suggestions" message="The analysis finished, but no catalogue pieces matched. Try again with another photo or another room." />
        ) : (
          result.recommendations.map((r) => {
            const fit = fitLabel(r.fitStatus);
            const inStock = r.stock > 0;
            return (
              <View key={r.id} style={styles.rec}>
                <Pressable onPress={() => navigation.navigate('ProductDetail', { productId: r.id })} accessibilityRole="button" accessibilityLabel={`${r.name}, ${formatPrice(r.price)}. Open`} style={({ pressed }) => [styles.recTop, pressed && styles.pressed]}>
                  <ProductImage uri={productImage(r.imageUrl)} label={r.name} style={styles.recImage} />
                  <View style={styles.recInfo}>
                    <Text style={styles.recName} numberOfLines={2}>
                      {r.name}
                    </Text>
                    <Text style={styles.price}>{formatPrice(r.price)}</Text>
                    {fit ? <Text style={[styles.fit, { color: FIT_COLOR[fit.tone] }]}>{fit.text}</Text> : null}
                    {r.fitWarning ? <Text style={styles.muted}>{r.fitWarning}</Text> : null}
                    {r.widthCm !== null && r.depthCm !== null ? (
                      <Text style={styles.muted}>
                        {Math.round(r.widthCm)} × {Math.round(r.depthCm)}
                        {r.heightCm !== null ? ` × ${Math.round(r.heightCm)}` : ''} cm
                      </Text>
                    ) : null}
                  </View>
                </Pressable>
                <View style={styles.recActions}>
                  <Button title={inStock ? 'Add to cart' : 'Out of stock'} onPress={() => addToCart(r)} disabled={!inStock || !cart.ready} style={styles.grow} accessibilityLabel={inStock ? `Add ${r.name} to cart` : 'Out of stock'} />
                  <FavoriteButton productId={r.id} productName={r.name} size={MIN_HEART} onError={(m) => setNotice({ text: m, tone: 'error' })} />
                </View>
              </View>
            );
          })
        )}

        <View style={styles.card}>
          <Text style={styles.heading}>Next</Text>
          <Text style={styles.muted}>The 3D room view and automatic layout are not in the mobile app yet. Your scan stays open here until you leave the app, sign out or scan again.</Text>
          <Button title="Open the room viewer" variant="outline" onPress={() => navigation.navigate('RoomViewer', { uploadId: result.uploadId })} />
          <Button title="Scan another room" variant="ghost" onPress={() => navigation.goBack()} />
        </View>
      </ScrollView>
    </SafeAreaView>
  );
}

const MIN_HEART = 48;

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: colors.background },
  content: { padding: spacing.lg, gap: spacing.lg, paddingBottom: spacing.xxl },
  photo: { width: '100%', height: 260, borderRadius: radius.lg, backgroundColor: colors.sand },
  card: { backgroundColor: colors.surface, borderRadius: radius.lg, padding: spacing.lg, gap: spacing.sm, ...shadows.card },
  heading: { ...typography.subheading, color: colors.ink },
  body: { ...typography.body, color: colors.text },
  strong: { ...typography.heading, color: colors.accentDark },
  muted: { ...typography.small, color: colors.textSecondary },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm },
  chip: { backgroundColor: colors.accentSoft, borderRadius: radius.pill, paddingHorizontal: spacing.md, paddingVertical: spacing.xs },
  chipText: { ...typography.caption, color: colors.accentDark },
  rec: { backgroundColor: colors.surface, borderRadius: radius.lg, padding: spacing.md, gap: spacing.md, ...shadows.card },
  recTop: { flexDirection: 'row', gap: spacing.md },
  pressed: { opacity: 0.85 },
  recImage: { width: 96, height: 96, borderRadius: radius.md, backgroundColor: colors.sand },
  recInfo: { flex: 1, gap: spacing.xs },
  recName: { ...typography.subheading, color: colors.text },
  price: { ...typography.subheading, color: colors.accentDark },
  fit: { ...typography.caption, fontWeight: '700' },
  recActions: { flexDirection: 'row', alignItems: 'center', gap: spacing.md },
  grow: { flex: 1 },
});
