import { StyleSheet, View } from 'react-native';

import { colors } from '../theme';

const STEPS = 16;

/**
 * A dark fade from clear (top) to `strength` (bottom) laid over a photograph so
 * white text on it stays readable. Stacked translucent strips, because the
 * gradient package is not installed (and this needs no native code).
 */
export function Scrim({ strength = 0.78, from = 0.25 }: { strength?: number; from?: number }) {
  return (
    <View pointerEvents="none" style={StyleSheet.absoluteFill}>
      {Array.from({ length: STEPS }, (_, i) => {
        const t = i / (STEPS - 1);
        const opacity = t < from ? 0 : ((t - from) / (1 - from)) ** 1.4 * strength;
        return <View key={i} style={{ flex: 1, backgroundColor: colors.scrim, opacity }} />;
      })}
    </View>
  );
}
