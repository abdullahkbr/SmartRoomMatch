import { Ionicons } from '@expo/vector-icons';
import { useEffect, useState } from 'react';
import { ActivityIndicator, Image, StyleSheet, View, type StyleProp, type ViewStyle } from 'react-native';

import { colors } from '../theme';

interface ProductImageProps {
  /** The address to load, or null when the product has no picture. */
  uri: string | null;
  /** Read aloud by screen readers. */
  label: string;
  style?: StyleProp<ViewStyle>;
  /** contain (default) shows a whole product; cover fills the frame, for photographs. */
  fit?: 'contain' | 'cover';
  /** Show the quiet icon when there is no picture (default). Banners turn it off and keep their own background. */
  placeholder?: boolean;
}

/**
 * A product picture that never leaves a hole: a spinner while it loads, and a
 * quiet placeholder when there is no address or the download fails.
 */
export function ProductImage({ uri, label, style, fit = 'contain', placeholder = true }: ProductImageProps) {
  const [failed, setFailed] = useState(false);
  const [loading, setLoading] = useState(!!uri);

  useEffect(() => {
    setFailed(false);
    setLoading(!!uri);
  }, [uri]);

  const showImage = !!uri && !failed;
  return (
    <View style={[styles.box, style]} accessible accessibilityRole="image" accessibilityLabel={label}>
      {showImage ? (
        <Image
          source={{ uri }}
          style={styles.fill}
          resizeMode={fit}
          onLoadEnd={() => setLoading(false)}
          onError={() => {
            setFailed(true);
            setLoading(false);
          }}
        />
      ) : placeholder ? (
        <Ionicons name="image-outline" size={36} color={colors.textMuted} />
      ) : null}
      {showImage && loading ? <ActivityIndicator style={styles.spinner} color={colors.accent} /> : null}
    </View>
  );
}

const styles = StyleSheet.create({
  box: { backgroundColor: colors.backgroundAlt, alignItems: 'center', justifyContent: 'center', overflow: 'hidden' },
  fill: { width: '100%', height: '100%' },
  spinner: { position: 'absolute' },
});
