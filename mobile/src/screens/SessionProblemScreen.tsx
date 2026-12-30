import { StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { Button } from '../components';
import { useAuth } from '../auth';
import { colors, radius, spacing, typography } from '../theme';

/**
 * Shown when the app is signed in on this phone but cannot reach the server to
 * confirm it (no Wi-Fi, server off). The sign-in is kept: Retry checks again,
 * and "Sign out" lets someone leave the phone's account on purpose.
 */
export function SessionProblemScreen() {
  const { problem, retry, signOut } = useAuth();
  return (
    <SafeAreaView style={styles.root}>
      <View style={styles.card}>
        <Text style={styles.title} accessibilityRole="header">
          Cannot check your sign-in
        </Text>
        <Text style={styles.body}>{problem ?? 'The RoomFit server could not be reached.'}</Text>
        <Text style={styles.body}>You are still signed in on this phone. Check that it is on the same Wi-Fi as the server, then try again.</Text>
        <Button title="Try again" onPress={() => void retry()} />
        <Button title="Sign out of this phone" variant="ghost" onPress={() => void signOut()} />
      </View>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: colors.background, justifyContent: 'center', padding: spacing.xl },
  card: { backgroundColor: colors.surface, borderRadius: radius.lg, borderWidth: 1, borderColor: colors.border, padding: spacing.xl, gap: spacing.md },
  title: { ...typography.heading, color: colors.text },
  body: { ...typography.body, color: colors.textSecondary },
});
