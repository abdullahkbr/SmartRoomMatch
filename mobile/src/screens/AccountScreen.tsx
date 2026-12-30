import { useFocusEffect } from '@react-navigation/native';
import { useCallback, useRef, useState } from 'react';
import { ActivityIndicator, Pressable, StyleSheet, Text, View } from 'react-native';

import { api } from '../api';
import { useAuth } from '../auth';
import { Banner, Button, Screen, StateMessage, TextField } from '../components';
import { formatOrderDate, orderHistory, parseOrderNumber, trackOrder, useOrderHistory, validateLookup, type LookupErrors } from '../orders';
import { formatPrice } from '../products';
import { phoneDigits } from '../checkout';
import { colors, MIN_TOUCH, radius, spacing, typography } from '../theme';
import type { TabScreenProps } from '../types/navigation';

const METHOD: Record<string, string> = { cod: 'Cash on Delivery', safepay: 'Safepay' };

/** The customer's account: who is signed in, the orders this phone remembers, and a way to find any order by number and phone. */
export function AccountScreen({ navigation }: TabScreenProps<'Account'>) {
  const { customer, signOut } = useAuth();
  const { orders, reload } = useOrderHistory();
  const memberSince = customer?.created_at ? formatOrderDate(customer.created_at) : '';

  // Orders placed in the checkout appear when the customer comes back to this tab.
  useFocusEffect(
    useCallback(() => {
      void reload();
    }, [reload]),
  );

  const [orderNumber, setOrderNumber] = useState('');
  const [phone, setPhone] = useState('');
  const [errors, setErrors] = useState<LookupErrors>({});
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const running = useRef(false);

  const find = async () => {
    if (running.current || !customer) return;
    const found = validateLookup(orderNumber, phone);
    setErrors(found);
    setProblem(null);
    if (found.orderNumber || found.phone) return;
    const id = parseOrderNumber(orderNumber);
    if (id === null) return;
    running.current = true;
    setBusy(true);
    try {
      const digits = phoneDigits(phone);
      const result = await trackOrder(api, id, digits);
      if (result.kind !== 'found') return setProblem(result.message);
      // Found by the backend: remember it (with the phone, in secure storage) so it can be reopened without typing again.
      const saved = await orderHistory.remember(customer.id, { orderId: id, phone: digits, total: result.value.total, paymentMethod: result.value.paymentMethod });
      if (!saved) {
        setProblem('We found the order but could not save it on this phone, so it cannot be opened from here. Please try again.');
        return;
      }
      setOrderNumber('');
      setPhone('');
      await reload();
      navigation.navigate('OrderDetail', { orderId: id });
    } finally {
      running.current = false;
      setBusy(false);
    }
  };

  return (
    <Screen>
      <View style={styles.card}>
        <Text style={styles.caption}>Signed in as</Text>
        <Text style={styles.name}>{customer?.name}</Text>
        <Text style={styles.email}>{customer?.email}</Text>
        {memberSince ? <Text style={styles.caption}>Member since {memberSince}</Text> : null}
        <Button title="Account settings" variant="outline" onPress={() => navigation.navigate('AccountSettings')} />
      </View>

      <View style={styles.section}>
        <Text style={styles.heading} accessibilityRole="header">
          Saved designs
        </Text>
        <Text style={styles.email}>Room layouts you saved to your account.</Text>
        <Button title="Open saved designs" variant="outline" onPress={() => navigation.navigate('SavedDesigns')} />
      </View>

      <View style={styles.section}>
        <Text style={styles.heading} accessibilityRole="header">
          My orders
        </Text>
        {orders === undefined ? (
          <ActivityIndicator color={colors.accent} style={styles.loading} accessibilityLabel="Loading your orders" />
        ) : orders.length === 0 ? (
          <StateMessage icon="receipt-outline" title="No orders yet" message="Orders you place on this phone, or find below, will be kept here." />
        ) : (
          orders.map((o) => (
            <Pressable
              key={o.orderId}
              onPress={() => navigation.navigate('OrderDetail', { orderId: o.orderId })}
              accessibilityRole="button"
              accessibilityLabel={`Order ${o.orderId}, ${formatPrice(o.total)}. Open`}
              style={({ pressed }) => [styles.order, pressed && styles.pressed]}
            >
              <View style={styles.orderText}>
                <Text style={styles.orderTitle}>Order #{o.orderId}</Text>
                <Text style={styles.orderMeta}>
                  {[METHOD[o.paymentMethod], o.savedAt ? formatOrderDate(new Date(o.savedAt).toISOString()) : ''].filter(Boolean).join(' · ')}
                </Text>
              </View>
              <Text style={styles.orderTotal}>{formatPrice(o.total)}</Text>
            </Pressable>
          ))
        )}
      </View>

      <View style={styles.section}>
        <Text style={styles.heading} accessibilityRole="header">
          Find an order
        </Text>
        <Text style={styles.email}>Enter the order number and the phone number the order was placed with.</Text>
        <TextField label="Order number" value={orderNumber} onChangeText={setOrderNumber} keyboardType="number-pad" maxLength={11} error={errors.orderNumber} placeholder="e.g. 41" />
        <TextField label="Phone number" value={phone} onChangeText={setPhone} keyboardType="phone-pad" maxLength={20} error={errors.phone} placeholder="03XX XXXXXXX" autoComplete="tel" />
        {problem ? <Banner message={problem} /> : null}
        <Button title="Track order" onPress={() => void find()} loading={busy} />
      </View>

      <View style={styles.section}>
        <Button title="Sign out" variant="outline" onPress={() => void signOut()} />
      </View>
    </Screen>
  );
}

const styles = StyleSheet.create({
  card: { backgroundColor: colors.surface, borderRadius: radius.lg, borderWidth: 1, borderColor: colors.border, padding: spacing.xl, gap: spacing.sm },
  caption: { ...typography.caption, color: colors.textSecondary },
  name: { ...typography.heading, color: colors.text },
  email: { ...typography.body, color: colors.textSecondary },
  section: { gap: spacing.md },
  heading: { ...typography.subheading, color: colors.text },
  loading: { padding: spacing.xl },
  order: {
    minHeight: MIN_TOUCH,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: spacing.md,
    backgroundColor: colors.surface,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.border,
    padding: spacing.lg,
  },
  pressed: { opacity: 0.85 },
  orderText: { flex: 1, gap: 2 },
  orderTitle: { ...typography.subheading, color: colors.text },
  orderMeta: { ...typography.caption, color: colors.textSecondary },
  orderTotal: { ...typography.subheading, color: colors.accentDark },
});
