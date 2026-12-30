import { useFocusEffect, useNavigation } from '@react-navigation/native';
import type { NativeStackNavigationProp } from '@react-navigation/native-stack';
import { useCallback } from 'react';
import { StyleSheet, Text, View } from 'react-native';

import { usePendingPayment } from '../payments';
import { formatPrice } from '../products';
import { colors, radius, shadows, spacing, typography } from '../theme';
import type { RootStackParamList } from '../types/navigation';
import { Button } from './Button';

/**
 * Shown when this customer has a Safepay order waiting to be paid, so it can be
 * found again after the app was closed. Nothing is shown otherwise. It says what
 * is waiting, not whether it will succeed: the Payment screen asks the backend.
 */
export function PendingPaymentBanner() {
  const navigation = useNavigation<NativeStackNavigationProp<RootStackParamList>>();
  const { pending, reload } = usePendingPayment();
  useFocusEffect(
    useCallback(() => {
      void reload();
    }, [reload]),
  );
  if (!pending) return null;
  return (
    <View style={styles.card}>
      <View style={styles.text}>
        <Text style={styles.title}>Payment waiting</Text>
        <Text style={styles.body}>
          Order #{pending.orderId} · {formatPrice(pending.total)} is waiting for your Safepay payment.
        </Text>
      </View>
      <Button title="Continue" onPress={() => navigation.navigate('Payment')} accessibilityLabel={`Continue payment for order ${pending.orderId}`} />
    </View>
  );
}

const styles = StyleSheet.create({
  card: { backgroundColor: colors.surface, borderRadius: radius.lg, borderLeftWidth: 4, borderLeftColor: colors.brass, padding: spacing.lg, gap: spacing.md, ...shadows.card },
  text: { gap: 2 },
  title: { ...typography.subheading, color: colors.ink },
  body: { ...typography.small, color: colors.textSecondary },
});
