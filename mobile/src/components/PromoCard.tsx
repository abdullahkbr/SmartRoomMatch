import { Pressable, StyleSheet, Text, View } from 'react-native';

import { colors, radius, shadows, spacing, typography } from '../theme';
import { ProductImage } from './ProductImage';
import { Scrim } from './Scrim';

interface PromoCardProps {
  uri: string | null;
  height: number;
  eyebrow: string;
  title: string;
  copy: string;
  action: string;
  onPress: () => void;
}

/** A full-width photograph card with a message and one action (used for the room scanner). */
export function PromoCard({ uri, height, eyebrow, title, copy, action, onPress }: PromoCardProps) {
  return (
    <Pressable onPress={onPress} accessibilityRole="button" accessibilityLabel={`${title}. ${action}`} style={({ pressed }) => [styles.frame, { height }, pressed && styles.pressed]}>
      <ProductImage uri={uri} label="" fit="cover" placeholder={false} style={styles.photo} />
      <Scrim strength={0.85} from={0.1} />
      <View style={styles.content}>
        <Text style={styles.eyebrow}>{eyebrow}</Text>
        <Text style={styles.title}>{title}</Text>
        <Text style={styles.copy}>{copy}</Text>
        <View style={styles.cta}>
          <Text style={styles.ctaText}>{action}</Text>
        </View>
      </View>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  frame: { borderRadius: radius.xl, overflow: 'hidden', backgroundColor: colors.ink, ...shadows.raised },
  pressed: { opacity: 0.92 },
  photo: { ...StyleSheet.absoluteFill, backgroundColor: colors.ink },
  content: { flex: 1, justifyContent: 'flex-end', padding: spacing.xl, gap: spacing.xs },
  eyebrow: { ...typography.eyebrow, color: '#e2cb9b' },
  title: { ...typography.display, color: colors.onAccent },
  copy: { ...typography.small, color: 'rgba(255,255,255,0.88)', maxWidth: 420 },
  cta: { alignSelf: 'flex-start', marginTop: spacing.sm, minHeight: 44, justifyContent: 'center', paddingHorizontal: spacing.lg, borderRadius: radius.pill, backgroundColor: colors.brass },
  ctaText: { ...typography.button, color: colors.onAccent },
});
