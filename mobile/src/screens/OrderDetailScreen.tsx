import { useState } from 'react';
import { ActivityIndicator, ScrollView, StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { useAuth } from '../auth';
import { Button, StateMessage } from '../components';
import { describePayment, formatOrderDate, orderHistory, orderStatusLabel, trackOrder, useOrderResource } from '../orders';
import { formatPrice } from '../products';
import { colors, radius, shadows, spacing, typography } from '../theme';
import type { RootStackScreenProps } from '../types/navigation';

const TONE = { good: colors.success, wait: colors.brass, bad: colors.danger, neutral: colors.textSecondary } as const;

/** One order's progress, read from the backend each time it opens. The phone comes from secure storage, not from navigation. */
export function OrderDetailScreen({ navigation, route }: RootStackScreenProps<'OrderDetail'>) {
  const { orderId } = route.params;
  const { customer } = useAuth();
  const { state, reload } = useOrderResource(orderId, trackOrder);
  const [removing, setRemoving] = useState(false);

  const remove = async () => {
    if (!customer) return;
    setRemoving(true);
    await orderHistory.forget(customer.id, orderId);
    navigation.goBack();
  };

  let body;
  if (state.status === 'loading') {
    body = <ActivityIndicator size="large" color={colors.accent} style={styles.loading} accessibilityLabel="Loading order" />;
  } else if (state.status === 'unknown') {
    body = <StateMessage icon="lock-closed-outline" title="This order is not saved on this phone" message="Use Find an order on the Account tab with your order number and phone number." action={{ title: 'Back', onPress: () => navigation.goBack() }} />;
  } else if (state.result.kind === 'found') {
    const o = state.result.value;
    const pay = describePayment(o.paymentMethod, o.paymentStatus, o.status);
    const date = formatOrderDate(o.createdAt);
    body = (
      <>
        <View style={styles.card}>
          <Text style={styles.heading}>Order #{o.id}</Text>
          {date ? <Text style={styles.muted}>Placed {date}</Text> : null}
          <Row label="Order status" value={orderStatusLabel(o.status)} />
          <Row label="Payment method" value={o.paymentMethod === 'safepay' ? 'Safepay (online)' : o.paymentMethod === 'cod' ? 'Cash on Delivery' : o.paymentMethod} />
          <View style={styles.row}>
            <Text style={styles.rowLabel}>Payment</Text>
            <Text style={[styles.rowValue, { color: TONE[pay.tone], flex: 1, textAlign: 'right' }]} accessibilityLiveRegion="polite">
              {pay.label}
            </Text>
          </View>
          <Row label="Total" value={formatPrice(o.total)} strong />
        </View>

        {o.items.length ? (
          <View style={styles.card}>
            <Text style={styles.heading}>Items</Text>
            {o.items.map((i, n) => (
              <View key={`${i.name}-${n}`} style={styles.row}>
                <Text style={styles.itemName} numberOfLines={2}>
                  {i.quantity} × {i.name}
                </Text>
                <Text style={styles.rowValue}>{formatPrice(i.price * i.quantity)}</Text>
              </View>
            ))}
          </View>
        ) : null}

        <Button title="View receipt" onPress={() => navigation.navigate('Receipt', { orderId })} />
        <Button title="Refresh" variant="outline" onPress={reload} />
        <Button title="Remove from this phone" variant="ghost" loading={removing} onPress={() => void remove()} />
      </>
    );
  } else {
    const r = state.result;
    body = (
      <StateMessage
        icon={r.kind === 'offline' ? 'cloud-offline-outline' : 'alert-circle-outline'}
        title={r.kind === 'not_found' ? 'We cannot find this order' : r.kind === 'offline' ? 'No connection' : 'Could not load this order'}
        message={r.message}
        action={{ title: 'Try again', onPress: reload }}
      />
    );
  }

  return (
    <SafeAreaView style={styles.root} edges={['left', 'right', 'bottom']}>
      <ScrollView contentContainerStyle={styles.content}>
        {body}
        {state.status === 'done' && state.result.kind === 'not_found' ? <Button title="Remove from this phone" variant="ghost" loading={removing} onPress={() => void remove()} /> : null}
      </ScrollView>
    </SafeAreaView>
  );
}

function Row({ label, value, strong = false }: { label: string; value: string; strong?: boolean }) {
  return (
    <View style={styles.row}>
      <Text style={styles.rowLabel}>{label}</Text>
      <Text style={[styles.rowValue, strong && styles.rowStrong]}>{value}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: colors.sand },
  content: { padding: spacing.lg, gap: spacing.lg, paddingBottom: spacing.xxl },
  loading: { marginTop: spacing.xxl },
  card: { backgroundColor: colors.surface, borderRadius: radius.lg, padding: spacing.lg, gap: spacing.sm, ...shadows.card },
  heading: { ...typography.subheading, color: colors.ink },
  muted: { ...typography.small, color: colors.textSecondary },
  row: { flexDirection: 'row', justifyContent: 'space-between', gap: spacing.md },
  rowLabel: { ...typography.small, color: colors.textSecondary },
  rowValue: { ...typography.small, fontWeight: '600', color: colors.ink },
  rowStrong: { ...typography.subheading, color: colors.accentDark },
  itemName: { ...typography.small, color: colors.text, flex: 1 },
});
