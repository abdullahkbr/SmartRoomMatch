import { Ionicons } from '@expo/vector-icons';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { productImage } from '../products/instance';
import type { RoomLook } from '../home/rooms';
import { colors, radius, shadows, spacing, typography } from '../theme';
import { ProductImage } from './ProductImage';
import { Scrim } from './Scrim';

interface RoomCardProps {
  room: string;
  look: RoomLook;
  width: number;
  height: number;
  onPress: (room: string) => void;
}

/**
 * One room: its photograph with the name over it; or a real product picture of
 * that room on sand; or, with neither, a large icon. Opens the Shop on that room.
 */
export function RoomCard({ room, look, width, height, onPress }: RoomCardProps) {
  const photo = look.kind === 'photo';
  return (
    <Pressable
      onPress={() => onPress(room)}
      accessibilityRole="button"
      accessibilityLabel={`Shop ${room}`}
      style={({ pressed }) => [styles.card, { width, height }, pressed && styles.pressed]}
    >
      {look.kind === 'icon' ? (
        <View style={styles.iconTile}>
          <Ionicons name={look.icon as keyof typeof Ionicons.glyphMap} size={44} color={colors.accentDark} />
        </View>
      ) : (
        <ProductImage uri={productImage(look.path)} label={room} fit={photo ? 'cover' : 'contain'} style={photo ? styles.photo : styles.product} />
      )}
      {photo ? <Scrim strength={0.7} from={0.45} /> : null}
      <View style={styles.label}>
        <Text style={[styles.name, photo ? styles.onPhoto : styles.onSand]} numberOfLines={1}>
          {room}
        </Text>
        <Ionicons name="arrow-forward" size={16} color={photo ? colors.onAccent : colors.accentDark} />
      </View>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  card: { borderRadius: radius.lg, overflow: 'hidden', backgroundColor: colors.sandDeep, ...shadows.card },
  pressed: { opacity: 0.88 },
  photo: { ...StyleSheet.absoluteFill, backgroundColor: colors.ink },
  product: { ...StyleSheet.absoluteFill, backgroundColor: colors.sand, paddingBottom: 36 },
  iconTile: { ...StyleSheet.absoluteFill, alignItems: 'center', justifyContent: 'center', backgroundColor: colors.sand, paddingBottom: 36 },
  label: { position: 'absolute', left: 0, right: 0, bottom: 0, flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: spacing.sm, paddingHorizontal: spacing.md, paddingVertical: spacing.md },
  name: { ...typography.subheading, flex: 1 },
  onPhoto: { color: colors.onAccent },
  onSand: { color: colors.ink },
});
