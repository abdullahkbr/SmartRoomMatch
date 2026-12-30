import type { ReactElement, ReactNode } from 'react';
import { ScrollView, StyleSheet, View, type RefreshControlProps } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { colors, spacing } from '../theme';

interface ScreenProps {
  children: ReactNode;
  /** Scrolls when the content is taller than the screen (default). */
  scroll?: boolean;
  /** Pull-to-refresh, when the screen has something to refresh. */
  refreshControl?: ReactElement<RefreshControlProps>;
}

/**
 * The container every screen sits in: the RoomFit background, the standard
 * padding, and safe areas on the sides. The top and bottom are left to the
 * navigator's header and tab bar.
 */
export function Screen({ children, scroll = true, refreshControl }: ScreenProps) {
  return (
    <SafeAreaView style={styles.root} edges={['left', 'right']}>
      {scroll ? (
        <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled" refreshControl={refreshControl}>
          {children}
        </ScrollView>
      ) : (
        <View style={styles.content}>{children}</View>
      )}
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: colors.background },
  content: { padding: spacing.lg, gap: spacing.lg },
});
