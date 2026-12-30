import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Alert, KeyboardAvoidingView, Platform, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { api } from '../api';
import { useAuth } from '../auth';
import { useCart } from '../cart';
import {
  clearedOtp, createSubmitGuard, fetchQuote, fetchVerificationStatus, initialOtp, isCode, isValid, phoneDigits, phoneStepDone,
  quoteCovers, sendCode, submitCodOrder, submitSafepayOrder, validateCheckout, verifyCode,
  type CheckoutField, type CheckoutValues, type OtpState, type Quote,
} from '../checkout';
import { Banner, Button, StateMessage, TextField } from '../components';
import { orderHistory } from '../orders';
import { availableMethods, fetchPaymentInfo, METHOD_LABEL, pendingStore, resolveMethod, type PaymentInfo, type PaymentMethod } from '../payments';
import { catalogue, describeLoadError, formatPrice } from '../products';
import { colors, radius, shadows, spacing, typography } from '../theme';
import type { RootStackScreenProps } from '../types/navigation';

type QuoteState = { status: 'loading' } | { status: 'ready'; quote: Quote } | { status: 'error'; message: string };
type Notice = { tone: 'error' | 'info'; text: string; review?: boolean };

/** Cash on Delivery checkout: details, the server's price, optional phone verification, and the order. */
export function CheckoutScreen({ navigation }: RootStackScreenProps<'Checkout'>) {
  const { customer } = useAuth();
  const cart = useCart();
  const lines = useMemo(() => cart.lines.map((l) => ({ productId: l.productId, quantity: l.quantity })), [cart.lines]);

  // Name and e-mail start from the account (editable); phone and address are never assumed.
  const [values, setValues] = useState<CheckoutValues>({ name: customer?.name ?? '', email: customer?.email ?? '', phone: '', address: '' });
  const [attempted, setAttempted] = useState(false);
  const [touched, setTouched] = useState<Partial<Record<CheckoutField, boolean>>>({});
  const [serverFields, setServerFields] = useState<Partial<Record<CheckoutField, string>>>({});
  const [quote, setQuote] = useState<QuoteState>({ status: 'loading' });
  const [otp, setOtp] = useState<OtpState>(initialOtp);
  const [code, setCode] = useState('');
  const [otpBusy, setOtpBusy] = useState(false);
  const [otpMessage, setOtpMessage] = useState<{ tone: 'error' | 'info'; text: string } | null>(null);
  const [resendAt, setResendAt] = useState(0);
  const [now, setNow] = useState(Date.now());
  const [placing, setPlacing] = useState(false);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [ambiguous, setAmbiguous] = useState(false);
  const [info, setInfo] = useState<PaymentInfo | null>(null);
  const [method, setMethod] = useState<PaymentMethod>('cod');
  const methods = availableMethods(info);
  const selected = resolveMethod(method, methods);
  const guard = useRef(createSubmitGuard()).current;

  const errors = useMemo(() => validateCheckout(values), [values]);
  const shown = (f: CheckoutField) => serverFields[f] ?? (attempted || touched[f] ? errors[f] : undefined) ?? null;
  const set = (field: CheckoutField) => (text: string) => {
    setValues((v) => ({ ...v, [field]: text }));
    setServerFields((s) => (s[field] ? { ...s, [field]: undefined } : s));
  };
  const blur = (field: CheckoutField) => () => setTouched((t) => ({ ...t, [field]: true }));

  // The server's price for exactly this cart.
  const loadQuote = useCallback(async () => {
    if (!lines.length) return;
    setQuote({ status: 'loading' });
    try {
      const q = await fetchQuote(api, lines);
      setQuote({ status: 'ready', quote: q });
    } catch (e) {
      setQuote({ status: 'error', message: describeLoadError(e) });
    }
  }, [lines]);
  useEffect(() => {
    void loadQuote();
  }, [loadQuote]);

  // Does the server want a verified phone? (Off unless it says so.)
  useEffect(() => {
    let live = true;
    void fetchVerificationStatus(api).then((s) => {
      if (live && s) setOtp((o) => ({ ...o, required: s.required, available: s.available }));
    });
    return () => {
      live = false;
    };
  }, []);

  // Which payment methods the server offers (Safepay only when it is set up).
  useEffect(() => {
    let live = true;
    void fetchPaymentInfo(api).then((i) => live && setInfo(i));
    return () => {
      live = false;
    };
  }, []);

  // A Safepay order is already waiting to be paid: go to it instead of creating a second order.
  useEffect(() => {
    if (!customer) return;
    let live = true;
    void pendingStore.load(customer.id).then((p) => {
      if (live && p) navigation.replace('Payment');
    });
    return () => {
      live = false;
    };
  }, [customer, navigation]);

  // A tick only while a resend countdown is running.
  useEffect(() => {
    if (resendAt <= Date.now()) return;
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, [resendAt]);
  const wait = Math.max(0, Math.ceil((resendAt - now) / 1000));

  const verified = otp.required && phoneStepDone(otp, values.phone);
  const phoneOk = !errors.phone;

  const onSend = async () => {
    if (!phoneOk || otpBusy) return;
    setOtpBusy(true);
    setOtpMessage(null);
    try {
      const r = await sendCode(api, values.phone);
      setResendAt(Date.now() + r.resendIn * 1000);
      setNow(Date.now());
      setOtpMessage({ tone: 'info', text: 'We sent a code by text message. Enter it below.' });
    } catch (e) {
      setOtpMessage({ tone: 'error', text: describeLoadError(e) });
    } finally {
      setOtpBusy(false);
    }
  };
  const onVerify = async () => {
    if (!isCode(code) || otpBusy) return;
    setOtpBusy(true);
    setOtpMessage(null);
    try {
      const r = await verifyCode(api, values.phone, code);
      setOtp((o) => ({ ...o, token: r.token, verifiedPhone: phoneDigits(values.phone) }));
      setCode('');
      setOtpMessage({ tone: 'info', text: 'Phone verified.' });
    } catch (e) {
      setOtpMessage({ tone: 'error', text: describeLoadError(e) });
    } finally {
      setOtpBusy(false);
    }
  };

  const place = async () => {
    setAttempted(true);
    setNotice(null);
    if (!isValid(errors)) {
      setNotice({ tone: 'error', text: 'Please correct the highlighted details.' });
      return;
    }
    const ownerId = customer?.id;
    if (ownerId === undefined) return;
    const outcome = await guard.run(async () => {
      setPlacing(true);
      try {
        const input = { api, values, lines, quote: quote.status === 'ready' ? quote.quote : null, otp, ownerId };
        if (selected === 'safepay') {
          // Step one of two: the order is created and held. The cart stays until the payment is confirmed.
          return await submitSafepayOrder({
            ...input,
            onPlaced: async (order, id) => {
              await pendingStore.save(id, { orderId: order.id, phone: phoneDigits(values.phone), total: order.total, createdAt: Date.now() });
              // Also remembered for order history (not paid: its payment status is always read from the backend).
              await orderHistory.remember(id, { orderId: order.id, phone: phoneDigits(values.phone), total: order.total, paymentMethod: 'safepay' });
            },
          });
        }
        return await submitCodOrder({
          ...input,
          onPlaced: async (order, id) => {
            cart.clearFor(id); // only now: the server confirmed the order
            catalogue.clear(); // stock changed: the next screen reads it fresh
            await orderHistory.remember(id, { orderId: order.id, phone: phoneDigits(values.phone), total: order.total, paymentMethod: 'cod' });
          },
        });
      } finally {
        setPlacing(false);
      }
    });
    if (!outcome.ran) return; // a press while another was running
    const result = outcome.value;
    switch (result.kind) {
      case 'placed':
        if (selected === 'safepay') {
          // Step two happens on the payment screen, which reads the order from secure storage.
          navigation.replace('Payment', { autoStart: true });
          return;
        }
        navigation.reset({
          index: 1,
          routes: [
            { name: 'Tabs' },
            {
              name: 'OrderConfirmation',
              params: { orderId: result.order.id, total: result.order.total, items: result.order.items, emailSent: result.order.emailSent, customerName: values.name.trim(), shippingAddress: values.address.trim() },
            },
          ],
        });
        return;
      case 'conflict':
        setAmbiguous(false);
        setNotice(
          result.priceChanged
            ? { tone: 'info', text: 'Prices changed while you were checking out. Review the new total below, then place your order.' }
            : { tone: 'error', text: `${result.message} Nothing was ordered.`, review: true },
        );
        void loadQuote();
        return;
      case 'verification':
        setAmbiguous(false);
        setOtp((o) => ({ ...clearedOtp(o), required: true }));
        setOtpMessage({ tone: 'error', text: result.message });
        setNotice({ tone: 'error', text: 'Your phone needs to be verified again before the order can be placed.' });
        return;
      case 'invalid':
        setAmbiguous(false);
        setServerFields(result.fields);
        setNotice({ tone: 'error', text: result.message });
        return;
      case 'ambiguous':
        setAmbiguous(true);
        setNotice({ tone: 'error', text: result.message });
        return;
      case 'blocked':
        setNotice({ tone: 'error', text: result.message });
        return;
      default:
        setAmbiguous(false);
        setNotice({ tone: 'error', text: result.message });
    }
  };

  const onPlacePress = () => {
    if (!ambiguous) return void place();
    // The last attempt may have gone through: ordering again is the customer's informed choice.
    Alert.alert('Order again?', 'Your last attempt may already have been placed. Check your e-mail for a confirmation first. Place another order anyway?', [
      { text: 'Cancel', style: 'cancel' },
      { text: 'Place order again', style: 'destructive', onPress: () => void place() },
    ]);
  };

  if (!cart.ready || lines.length === 0) {
    return (
      <SafeAreaView style={styles.root} edges={['left', 'right', 'bottom']}>
        <StateMessage icon="bag-handle-outline" title="Your cart is empty" message="Add something to your cart before checking out." action={{ title: 'Back to the cart', onPress: () => navigation.goBack() }} />
      </SafeAreaView>
    );
  }

  const q = quote.status === 'ready' ? quote.quote : null;
  const covered = q ? quoteCovers(q, lines) : false;
  const priced = new Map(q?.lines.map((l) => [l.productId, l] as const));
  const otpBlocks = otp.required && !verified;
  const canPlace = !placing && covered && !otpBlocks;

  return (
    <SafeAreaView style={styles.root} edges={['left', 'right', 'bottom']}>
      <KeyboardAvoidingView style={styles.flex} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled" keyboardDismissMode="on-drag">
          <Text style={styles.heading}>Delivery details</Text>
          <View style={styles.card}>
            <TextField label="Full name" value={values.name} onChangeText={set('name')} onBlur={blur('name')} error={shown('name')} autoCapitalize="words" autoComplete="name" textContentType="name" maxLength={100} editable={!placing} />
            <TextField label="E-mail" value={values.email} onChangeText={set('email')} onBlur={blur('email')} error={shown('email')} keyboardType="email-address" autoCapitalize="none" autoComplete="email" textContentType="emailAddress" maxLength={254} editable={!placing} />
            <TextField label="Phone number" value={values.phone} onChangeText={set('phone')} onBlur={blur('phone')} error={shown('phone')} keyboardType="phone-pad" autoComplete="tel" textContentType="telephoneNumber" maxLength={20} editable={!placing} />
            <TextField label="Delivery address" value={values.address} onChangeText={set('address')} onBlur={blur('address')} error={shown('address')} multiline numberOfLines={3} autoCapitalize="sentences" autoComplete="street-address" textContentType="fullStreetAddress" maxLength={500} editable={!placing} />
          </View>

          {otp.required ? (
            <>
              <Text style={styles.heading}>Verify your phone</Text>
              <View style={styles.card}>
                {!otp.available ? (
                  <Banner message="Phone verification is required, but we cannot send text messages right now. Please try again later." />
                ) : verified ? (
                  <Banner tone="info" message="Phone verified." />
                ) : (
                  <>
                    <Text style={styles.help}>We will text a 6-digit code to the number above to confirm it is yours.</Text>
                    <Button title={wait > 0 ? `Send again in ${wait}s` : 'Send code'} variant="outline" onPress={() => void onSend()} disabled={!phoneOk || wait > 0} loading={otpBusy && !code} />
                    <TextField label="6-digit code" value={code} onChangeText={(t) => setCode(t.replace(/\D/g, ''))} keyboardType="number-pad" maxLength={6} autoComplete="sms-otp" textContentType="oneTimeCode" />
                    <Button title="Verify" onPress={() => void onVerify()} disabled={!isCode(code)} loading={otpBusy && isCode(code)} />
                  </>
                )}
                {otpMessage ? <Banner tone={otpMessage.tone} message={otpMessage.text} /> : null}
              </View>
            </>
          ) : null}

          <Text style={styles.heading}>Order summary</Text>
          <View style={styles.card}>
            {quote.status === 'loading' ? <Text style={styles.help}>Getting the current price…</Text> : null}
            {quote.status === 'error' ? (
              <>
                <Banner message={`Could not get the current price: ${quote.message}`} />
                <Button title="Try again" variant="outline" onPress={() => void loadQuote()} />
              </>
            ) : null}
            {q && !covered ? (
              <>
                <Banner message="We could not price everything in your cart. An item may no longer be available. Please review your cart." />
                <Button title="Back to the cart" variant="outline" onPress={() => navigation.goBack()} />
              </>
            ) : null}
            {cart.lines.map((l) => {
              const p = priced.get(l.productId);
              return (
                <View key={l.productId} style={styles.line}>
                  <Text style={styles.lineName} numberOfLines={2}>
                    {l.quantity} × {l.name}
                  </Text>
                  <View style={styles.lineEnd}>
                    {p && p.price < p.original ? <Text style={styles.was}>{formatPrice(p.original * l.quantity)}</Text> : null}
                    <Text style={styles.linePrice}>{p ? formatPrice(p.price * l.quantity) : '—'}</Text>
                  </View>
                </View>
              );
            })}
            {q && covered ? (
              <View style={styles.totals}>
                <TotalRow label="Subtotal" value={formatPrice(q.subtotal)} />
                {q.discount > 0 ? <TotalRow label="Discounts" value={`− ${formatPrice(q.discount)}`} tone="discount" /> : null}
                <TotalRow label="Total to pay" value={formatPrice(q.total)} strong />
              </View>
            ) : null}
          </View>

          <Text style={styles.heading}>Payment</Text>
          <View style={styles.card}>
            {methods.map((m) => (
              <Pressable
                key={m}
                onPress={() => setMethod(m)}
                disabled={placing}
                accessibilityRole="radio"
                accessibilityState={{ selected: selected === m, disabled: placing }}
                accessibilityLabel={METHOD_LABEL[m]}
                style={[styles.method, selected === m && styles.methodOn]}
              >
                <View style={[styles.radio, selected === m && styles.radioOn]} />
                <View style={styles.methodText}>
                  <Text style={styles.payTitle}>{METHOD_LABEL[m]}</Text>
                  <Text style={styles.help}>{m === 'cod' ? 'Pay in cash when your order arrives.' : 'Pay now by card or wallet on Safepay\'s secure page. Your order is held while you pay.'}</Text>
                </View>
              </Pressable>
            ))}
          </View>

          {notice ? <Banner tone={notice.tone} message={notice.text} /> : null}
          {notice?.review ? <Button title="Review my cart" variant="outline" onPress={() => navigation.goBack()} /> : null}
          <Button
            title={ambiguous ? 'Place the order again' : selected === 'safepay' ? (q && covered ? `Continue to payment · ${formatPrice(q.total)}` : 'Continue to payment') : q && covered ? `Place order · ${formatPrice(q.total)}` : 'Place order'}
            onPress={onPlacePress}
            loading={placing}
            disabled={!canPlace}
            accessibilityLabel={selected === 'safepay' ? 'Continue to online payment' : 'Place order, pay on delivery'}
          />
          {otpBlocks ? <Text style={styles.help}>Verify your phone to place the order.</Text> : null}
          <Button title="Back to the cart" variant="ghost" onPress={() => navigation.goBack()} disabled={placing} />
        </ScrollView>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

function TotalRow({ label, value, strong = false, tone }: { label: string; value: string; strong?: boolean; tone?: 'discount' }) {
  return (
    <View style={styles.totalRow}>
      <Text style={strong ? styles.totalStrongLabel : styles.totalLabel}>{label}</Text>
      <Text style={[strong ? styles.totalStrong : styles.totalValue, tone === 'discount' && { color: colors.danger }]}>{value}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: colors.sand },
  flex: { flex: 1 },
  content: { padding: spacing.lg, gap: spacing.md, paddingBottom: spacing.xxl },
  heading: { ...typography.display, color: colors.ink, marginTop: spacing.sm },
  card: { backgroundColor: colors.surface, borderRadius: radius.lg, padding: spacing.lg, gap: spacing.md, ...shadows.card },
  help: { ...typography.small, color: colors.textSecondary },
  line: { flexDirection: 'row', justifyContent: 'space-between', gap: spacing.md },
  lineName: { ...typography.small, color: colors.text, flex: 1 },
  lineEnd: { alignItems: 'flex-end' },
  linePrice: { ...typography.small, fontWeight: '600', color: colors.ink },
  was: { ...typography.caption, color: colors.textMuted, textDecorationLine: 'line-through' },
  totals: { gap: spacing.xs, borderTopWidth: 1, borderTopColor: colors.border, paddingTop: spacing.md },
  totalRow: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'baseline' },
  totalLabel: { ...typography.small, color: colors.textSecondary },
  totalValue: { ...typography.small, color: colors.ink },
  totalStrongLabel: { ...typography.subheading, color: colors.ink },
  totalStrong: { ...typography.display, color: colors.accentDark },
  payTitle: { ...typography.subheading, color: colors.ink },
  method: { flexDirection: 'row', alignItems: 'center', gap: spacing.md, padding: spacing.md, borderRadius: radius.md, borderWidth: 1, borderColor: colors.border },
  methodOn: { borderColor: colors.accent, backgroundColor: colors.accentSoft },
  methodText: { flex: 1, gap: 2 },
  radio: { width: 20, height: 20, borderRadius: 10, borderWidth: 2, borderColor: colors.borderStrong },
  radioOn: { borderColor: colors.accent, backgroundColor: colors.accent },
});
