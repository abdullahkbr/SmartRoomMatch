import { Ionicons } from '@expo/vector-icons';
import { ScrollView, StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { Button } from '../components';
import { formatPrice } from '../products';
import { colors, radius, shadows, spacing, typography } from '../theme';
import type { RootStackScreenProps } from '../types/navigation';

/** Shown only after the server confirmed the order. Everything here comes from its reply. */
export function OrderConfirmationScreen({ navigation, route }: RootStackScreenProps<'OrderConfirmation'>) {
  const { orderId, total, items, emailSent, customerName, shippingAddress, paymentMethod = 'cod' } = route.params;
  const online = paymentMethod === 'safepay';
  // Back to Home as the only place to go: the checkout screens are gone from the history.
  const goHome = () => navigation.reset({ index: 0, routes: [{ name: 'Tabs', params: { screen: 'Home' } }] });
  return (
    <SafeAreaView style={styles.root} edges={['left', 'right', 'bottom']}>
      <ScrollView contentContainerStyle={styles.content}>
        <View style={styles.hero}>
          <Ionicons name="checkmark-circle" size={64} color={colors.success} />
          <Text style={styles.title} accessibilityRole="header">
            {online ? 'Payment received' : 'Order placed'}
          </Text>
          <Text style={styles.sub}>
            {online ? 'Safepay has confirmed your payment.' : `Thank you, ${customerName.split(' ')[0]}. Your order has been received.`}
          </Text>
        </View>

        <View style={styles.card}>
          <Row label="Order number" value={`#${orderId}`} />
          <Row label="Payment" value={online ? 'Safepay (paid online)' : 'Cash on Delivery'} />
          <Row label={online ? 'Amount paid' : 'Total to pay on delivery'} value={formatPrice(total)} strong />
        </View>

        {items.length ? (
        <View style={styles.card}>
          <Text style={styles.heading}>Your items</Text>
          {items.map((i, n) => (
            <View key={`${i.name}-${n}`} style={styles.itemRow}>
              <Text style={styles.itemName} numberOfLines={2}>
                {i.quantity} × {i.name}
              </Text>
              <Text style={styles.itemPrice}>{formatPrice(i.price * i.quantity)}</Text>
            </View>
          ))}
        </View>
        ) : null}

        {shippingAddress ? (
          <View style={styles.card}>
            <Text style={styles.heading}>Delivering to</Text>
            <Text style={styles.body}>{customerName}</Text>
            <Text style={styles.body}>{shippingAddress}</Text>
          </View>
        ) : null}

        <Text style={styles.note}>
          {emailSent === true ? 'A confirmation e-mail has been sent. ' : emailSent === false ? 'We could not send a confirmation e-mail, so please note your order number. ' : ''}
          Please keep it: you will need it, with your phone number, to ask about this order.
        </Text>
        <Button title="Back to Home" onPress={goHome} />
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
  hero: { alignItems: 'center', gap: spacing.sm, paddingVertical: spacing.lg },
  title: { ...typography.displayLarge, color: colors.ink },
  sub: { ...typography.body, color: colors.inkSoft, textAlign: 'center' },
  card: { backgroundColor: colors.surface, borderRadius: radius.lg, padding: spacing.lg, gap: spacing.sm, ...shadows.card },
  heading: { ...typography.subheading, color: colors.ink },
  row: { flexDirection: 'row', justifyContent: 'space-between', gap: spacing.md },
  rowLabel: { ...typography.small, color: colors.textSecondary, flexShrink: 1 },
  rowValue: { ...typography.small, fontWeight: '600', color: colors.ink },
  rowStrong: { ...typography.subheading, color: colors.accentDark },
  itemRow: { flexDirection: 'row', justifyContent: 'space-between', gap: spacing.md },
  itemName: { ...typography.small, color: colors.text, flex: 1 },
  itemPrice: { ...typography.small, color: colors.ink },
  body: { ...typography.body, color: colors.textSecondary },
  note: { ...typography.small, color: colors.textSecondary },
});
