import { Pressable, StyleSheet, Text, View } from 'react-native';

import { colors, radius, shadows, spacing, typography } from '../theme';
import { ProductImage } from './ProductImage';
import { Scrim } from './Scrim';

interface HeroBannerProps {
  uri: string | null;
  height: number;
  onShop: () => void;
}

/** The editorial banner: a room photograph, the tagline over a dark fade, and the Shop now action. */
export function HeroBanner({ uri, height, onShop }: HeroBannerProps) {
  return (
    <View style={[styles.frame, { height }]}>
      {/* If the photo cannot load, the dark base keeps the text readable. */}
      <ProductImage uri={uri} label="A bright living room with a sofa, armchairs and a round coffee table" fit="cover" placeholder={false} style={styles.photo} />
      <Scrim strength={0.82} from={0.2} />
      <View style={styles.content}>
        <Text style={styles.eyebrow}>RoomFit</Text>
        <Text style={styles.title} accessibilityRole="header">
          Room-first furniture shopping
        </Text>
        <Text style={styles.copy}>Browse by room, then check how a piece fits yours with the room scanner.</Text>
        <Pressable onPress={onShop} accessibilityRole="button" accessibilityLabel="Shop now" style={({ pressed }) => [styles.cta, pressed && styles.pressed]}>
          <Text style={styles.ctaText}>Shop now</Text>
        </Pressable>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  frame: { borderRadius: radius.xl, overflow: 'hidden', backgroundColor: colors.ink, ...shadows.raised },
  photo: { ...StyleSheet.absoluteFill, backgroundColor: colors.ink },
  content: { flex: 1, justifyContent: 'flex-end', padding: spacing.xl, gap: spacing.sm },
  eyebrow: { ...typography.eyebrow, color: '#e2cb9b' },
  title: { ...typography.displayLarge, color: colors.onAccent },
  copy: { ...typography.small, color: 'rgba(255,255,255,0.88)', maxWidth: 420 },
  cta: { alignSelf: 'flex-start', marginTop: spacing.sm, minHeight: 48, justifyContent: 'center', paddingHorizontal: spacing.xl, borderRadius: radius.pill, backgroundColor: colors.onAccent },
  ctaText: { ...typography.button, color: colors.ink },
  pressed: { opacity: 0.85 },
});
