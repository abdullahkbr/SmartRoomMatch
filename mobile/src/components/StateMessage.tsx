import { Ionicons } from '@expo/vector-icons';
import { StyleSheet, Text, View } from 'react-native';

import { colors, spacing, typography } from '../theme';
import { Button } from './Button';

interface StateMessageProps {
  icon: keyof typeof Ionicons.glyphMap;
  title: string;
  message?: string;
  /** A button under the message (Try again, Clear search). */
  action?: { title: string; onPress: () => void };
}

/** Empty and error states: an icon, what happened, and what to do about it. */
export function StateMessage({ icon, title, message, action }: StateMessageProps) {
  return (
    <View style={styles.root} accessibilityLiveRegion="polite">
      <Ionicons name={icon} size={44} color={colors.textMuted} />
      <Text style={styles.title}>{title}</Text>
      {message ? <Text style={styles.message}>{message}</Text> : null}
      {action ? <Button title={action.title} onPress={action.onPress} variant="outline" /> : null}
    </View>
  );
}

const styles = StyleSheet.create({
  root: { alignItems: 'center', gap: spacing.md, padding: spacing.xl },
  title: { ...typography.subheading, color: colors.text, textAlign: 'center' },
  message: { ...typography.small, color: colors.textSecondary, textAlign: 'center' },
});
