import { ActivityIndicator, ScrollView, StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { Button, StateMessage } from '../components';
import { fetchReceipt, formatOrderDate, useOrderResource, type Receipt } from '../orders';
import { formatPrice } from '../products';
import { colors, radius, shadows, spacing, typography } from '../theme';
import type { RootStackScreenProps } from '../types/navigation';

/** The backend's receipt for one order, shown as it sent it. Whether payment was received is the backend's word (`payment.is_paid`), nothing else. */
export function ReceiptScreen({ navigation, route }: RootStackScreenProps<'Receipt'>) {
  const { orderId } = route.params;
  const { state, reload } = useOrderResource(orderId, fetchReceipt);

  let body;
  if (state.status === 'loading') {
    body = <ActivityIndicator size="large" color={colors.accent} style={styles.loading} accessibilityLabel="Loading receipt" />;
  } else if (state.status === 'unknown') {
    body = <StateMessage icon="lock-closed-outline" title="This order is not saved on this phone" message="Use Find an order on the Account tab with your order number and phone number." action={{ title: 'Back', onPress: () => navigation.goBack() }} />;
  } else if (state.result.kind === 'found') {
    body = <ReceiptView receipt={state.result.value} />;
  } else {
    const r = state.result;
    body = (
      <StateMessage
        icon={r.kind === 'offline' ? 'cloud-offline-outline' : 'alert-circle-outline'}
        title={r.kind === 'not_found' ? 'No receipt found' : r.kind === 'offline' ? 'No connection' : 'Could not load the receipt'}
        message={r.message}
        action={{ title: 'Try again', onPress: reload }}
      />
    );
  }

  return (
    <SafeAreaView style={styles.root} edges={['left', 'right', 'bottom']}>
      <ScrollView contentContainerStyle={styles.content}>{body}</ScrollView>
    </SafeAreaView>
  );
}

function ReceiptView({ receipt: r }: { receipt: Receipt }) {
  const date = formatOrderDate(r.orderDate);
  const money = (v: number) => (r.currency === 'PKR' ? formatPrice(v) : `${r.currency} ${v}`);
  const payColor = r.payment.isPaid ? colors.success : colors.brass;
  return (
    <>
      <View style={styles.card}>
        <Text style={styles.title} accessibilityRole="header">
          {r.title}
        </Text>
        {r.receiptNumber ? <Text style={styles.muted}>Receipt {r.receiptNumber}</Text> : null}
        <Text style={styles.muted}>
          Order #{r.orderId}
          {date ? ` · ${date}` : ''}
        </Text>
        {r.orderStatusLabel ? <Text style={styles.muted}>Status: {r.orderStatusLabel}</Text> : null}
      </View>

      <View style={styles.card}>
        <Text style={styles.heading}>Payment</Text>
        {r.payment.methodLabel ? <Text style={styles.body}>{r.payment.methodLabel}</Text> : null}
        <Text style={[styles.body, { color: payColor, fontWeight: '600' }]}>{r.payment.label}</Text>
        {r.payment.notice ? <Text style={styles.muted}>{r.payment.notice}</Text> : null}
        {r.refundDue !== null ? <Text style={styles.body}>Refund due: {money(r.refundDue)}</Text> : null}
      </View>

      <View style={styles.card}>
        <Text style={styles.heading}>Items</Text>
        {r.items.map((i, n) => (
          <View key={`${i.name}-${n}`} style={styles.row}>
            <View style={styles.itemText}>
              <Text style={styles.body} numberOfLines={2}>
                {i.name}
              </Text>
              <Text style={styles.muted}>
                {i.quantity} × {money(i.unitPrice)}
              </Text>
            </View>
            <Text style={styles.value}>{money(i.lineTotal)}</Text>
          </View>
        ))}
        <View style={styles.rule} />
        <Row label="Subtotal" value={money(r.subtotal)} />
        {r.discount ? <Row label={r.discount.code ? `Discount (${r.discount.code})` : 'Discount'} value={`− ${money(r.discount.amount)}`} /> : null}
        {r.adjustments !== 0 ? <Row label="Other adjustments" value={money(r.adjustments)} /> : null}
        <Row label="Total" value={money(r.total)} strong />
      </View>

      <View style={styles.card}>
        <Text style={styles.heading}>Customer</Text>
        {r.customer.name ? <Text style={styles.body}>{r.customer.name}</Text> : null}
        {r.customer.email ? <Text style={styles.muted}>{r.customer.email}</Text> : null}
        {r.customer.address ? <Text style={styles.muted}>{r.customer.address}</Text> : null}
      </View>
    </>
  );
}

function Row({ label, value, strong = false }: { label: string; value: string; strong?: boolean }) {
  return (
    <View style={styles.row}>
      <Text style={styles.muted}>{label}</Text>
      <Text style={[styles.value, strong && styles.strong]}>{value}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: colors.sand },
  content: { padding: spacing.lg, gap: spacing.lg, paddingBottom: spacing.xxl },
  loading: { marginTop: spacing.xxl },
  card: { backgroundColor: colors.surface, borderRadius: radius.lg, padding: spacing.lg, gap: spacing.sm, ...shadows.card },
  title: { ...typography.heading, color: colors.ink },
  heading: { ...typography.subheading, color: colors.ink },
  body: { ...typography.body, color: colors.text },
  muted: { ...typography.small, color: colors.textSecondary },
  row: { flexDirection: 'row', justifyContent: 'space-between', gap: spacing.md },
  itemText: { flex: 1 },
  value: { ...typography.small, fontWeight: '600', color: colors.ink },
  strong: { ...typography.subheading, color: colors.accentDark },
  rule: { height: 1, backgroundColor: colors.border },
});
