import { StyleSheet, Text, View } from 'react-native';

import { config } from '../config';
import { useBackendStatus } from '../hooks/useBackendStatus';
import { colors, radius, spacing, typography } from '../theme';
import { Button } from './Button';

/** Shows whether the app is configured for, and can reach, the RoomFit backend. For development; it changes nothing. */
export function ConnectionStatus() {
  const { status, recheck } = useBackendStatus();

  let tone: string = colors.textSecondary;
  let headline = 'Checking the server…';
  let detail: string[] = [];

  if (status.state === 'unconfigured') {
    tone = colors.danger;
    headline = 'The app is not configured yet';
    detail = [...status.problems, 'Copy .env.example to .env, fill it in, then restart Expo (see README.md).'];
  } else if (status.state === 'online') {
    tone = colors.success;
    headline = 'Connected to the RoomFit server';
    detail = [config.apiBaseUrl];
  } else if (status.state === 'offline') {
    tone = colors.danger;
    headline = 'Cannot reach the RoomFit server';
    detail = [status.message, config.apiBaseUrl];
  }

  return (
    <View style={styles.box} accessibilityLiveRegion="polite">
      <View style={styles.row}>
        <View style={[styles.dot, { backgroundColor: tone }]} />
        <Text style={[styles.headline, { color: tone }]}>{headline}</Text>
      </View>
      {detail.map((line) => (
        <Text key={line} style={styles.detail}>
          {line}
        </Text>
      ))}
      {config.isConfigured && status.state !== 'checking' ? <Button title="Check again" variant="outline" onPress={recheck} /> : null}
    </View>
  );
}

const styles = StyleSheet.create({
  box: {
    backgroundColor: colors.surface,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: radius.lg,
    padding: spacing.lg,
    gap: spacing.sm,
  },
  row: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm },
  dot: { width: 10, height: 10, borderRadius: 5 },
  headline: { ...typography.subheading },
  detail: { ...typography.small, color: colors.textSecondary },
});
