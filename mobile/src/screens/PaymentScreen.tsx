import { Ionicons } from '@expo/vector-icons';
import { useCallback, useEffect, useRef, useState } from 'react';
import { ActivityIndicator, AppState, ScrollView, StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { api, isApiError } from '../api';
import { useAuth } from '../auth';
import { useCart } from '../cart';
import { createSubmitGuard } from '../checkout';
import { Banner, Button, StateMessage } from '../components';
import {
  cameBackToApp, checkPayment, describeStatus, openInBrowser, openPaymentSession, pendingStore, pollPaymentStatus,
  type PaymentCheck, type PendingPayment, type StatusView,
} from '../payments';
import { catalogue, describeLoadError, formatPrice } from '../products';
import { colors, radius, shadows, spacing, typography } from '../theme';
import type { RootStackScreenProps } from '../types/navigation';

const sleep = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

const WAITING: StatusView = {
  title: 'Waiting for your payment',
  text: 'Your order is held while you pay on Safepay. Pay in the browser, then come back here: we will check with Safepay for you.',
  tone: 'waiting', canPay: true, canCheck: true, dismissible: false,
};

/**
 * Pays a Safepay order that is already created: opens Safepay's hosted page in the
 * system browser, then asks the BACKEND where the payment stands. A browser result
 * or a redirect never counts as payment. The order and phone come from secure
 * storage (per customer), so this works again after the app was closed.
 */
export function PaymentScreen({ navigation, route }: RootStackScreenProps<'Payment'>) {
  const { customer } = useAuth();
  const cart = useCart();
  const ownerId = customer?.id ?? null;

  const [pending, setPending] = useState<PendingPayment | null | undefined>(undefined);
  const [check, setCheck] = useState<PaymentCheck | null>(null);
  const [phase, setPhase] = useState<'idle' | 'starting' | 'checking'>('idle');
  const [message, setMessage] = useState<{ tone: 'error' | 'info'; text: string } | null>(null);
  const [gone, setGone] = useState(false);

  const guard = useRef(createSubmitGuard()).current;
  const cancelled = useRef(false);
  const waitingForReturn = useRef(false);
  const autoStarted = useRef(false);

  useEffect(() => {
    cancelled.current = false;
    return () => {
      cancelled.current = true;
    };
  }, []);

  useEffect(() => {
    let live = true;
    setPending(undefined);
    if (ownerId === null) return setPending(null);
    void pendingStore.load(ownerId).then((p) => live && setPending(p));
    return () => {
      live = false;
    };
  }, [ownerId]);

  const goHome = () => navigation.reset({ index: 0, routes: [{ name: 'Tabs', params: { screen: 'Home' } }] });

  /** Confirmed paid by the backend: now, and only now, the cart is cleared and the reminder removed. */
  const finishPaid = async (total: number) => {
    if (ownerId === null || !pending) return;
    cart.clearFor(ownerId);
    catalogue.clear();
    await pendingStore.clear(ownerId);
    navigation.reset({
      index: 1,
      routes: [{ name: 'Tabs' }, { name: 'OrderConfirmation', params: { paymentMethod: 'safepay', orderId: pending.orderId, total, items: [], emailSent: null, customerName: '', shippingAddress: '' } }],
    });
  };

  /** Ask the backend, a bounded number of times. */
  const refresh = async () => {
    if (!pending) return;
    const ran = await guard.run(async () => {
      setPhase('checking');
      setMessage(null);
      try {
        return await pollPaymentStatus({ check: () => checkPayment(api, pending.orderId, pending.phone), sleep, isCancelled: () => cancelled.current });
      } finally {
        setPhase('idle');
      }
    });
    if (!ran.ran || cancelled.current) return;
    const result = ran.value;
    if (result.outcome === 'final') {
      setCheck(result.check);
      if (result.check.status === 'paid') await finishPaid(result.check.total);
    } else if (result.outcome === 'timeout') {
      if (result.last) setCheck(result.last);
      setMessage({ tone: 'info', text: 'We stopped checking automatically. If you have paid, check again in a moment. Do not pay again.' });
    } else if (result.outcome === 'error') {
      if (isApiError(result.error) && result.error.status === 404) setGone(true);
      else setMessage({ tone: 'error', text: `Could not check the payment: ${describeLoadError(result.error)}` });
    }
  };

  /** Step two: get Safepay's page for this order and open it in the system browser. */
  const pay = async () => {
    if (!pending) return;
    let paidAlready = false;
    const ran = await guard.run(async () => {
      setPhase('starting');
      setMessage(null);
      try {
        const session = await openPaymentSession(api, pending.orderId, pending.phone);
        if (cancelled.current) return;
        if (session.kind === 'refused') return setMessage({ tone: 'error', text: session.message });
        if (session.kind === 'paid') {
          paidAlready = true;
          return;
        }
        const opened = await openInBrowser(session.url);
        if (!opened.opened) return setMessage({ tone: 'error', text: 'Could not open the payment page. Please try again.' });
        waitingForReturn.current = true;
        setMessage({ tone: 'info', text: 'Finish paying in the browser, then come back to RoomFit. We will check your payment when you return.' });
      } finally {
        setPhase('idle');
      }
    });
    if (ran.ran && paidAlready) void refresh(); // still verified through the status check
  };

  // Coming back from the browser: ask the backend.
  const latest = useRef({ refresh });
  latest.current = { refresh };
  useEffect(() => {
    let previous: string = AppState.currentState ?? 'active';
    const sub = AppState.addEventListener('change', (next) => {
      if (cameBackToApp(previous, next) && waitingForReturn.current) {
        waitingForReturn.current = false;
        void latest.current.refresh();
      }
      previous = next;
    });
    return () => sub.remove();
  }, []);

  // First look: straight to Safepay when arriving from checkout, else see where the payment stands.
  useEffect(() => {
    if (!pending || autoStarted.current) return;
    autoStarted.current = true;
    if (route.params?.autoStart) void pay();
    else void refresh();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pending]);

  const dismiss = useCallback(async () => {
    if (ownerId !== null) await pendingStore.clear(ownerId);
    goHome();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ownerId]);

  if (pending === undefined) {
    return (
      <SafeAreaView style={styles.root} edges={['left', 'right', 'bottom']}>
        <ActivityIndicator size="large" color={colors.accent} style={styles.loading} accessibilityLabel="Loading" />
      </SafeAreaView>
    );
  }
  if (pending === null) {
    return (
      <SafeAreaView style={styles.root} edges={['left', 'right', 'bottom']}>
        <StateMessage icon="card-outline" title="No payment is waiting" message="There is no Safepay payment to complete." action={{ title: 'Back to Home', onPress: goHome }} />
      </SafeAreaView>
    );
  }
  if (gone) {
    return (
      <SafeAreaView style={styles.root} edges={['left', 'right', 'bottom']}>
        <StateMessage icon="alert-circle-outline" title="We cannot find this order" message={`Order #${pending.orderId} could not be found. It may have expired and been removed. If you were charged, please contact us with your order number.`} action={{ title: 'Remove this reminder', onPress: () => void dismiss() }} />
      </SafeAreaView>
    );
  }

  const view = check ? describeStatus(check.status) : WAITING;
  const busy = phase !== 'idle';
  const amount = check?.total ?? pending.total;
  const icon = view.tone === 'success' ? 'checkmark-circle' : view.tone === 'bad' ? 'close-circle' : 'time';
  const color = view.tone === 'success' ? colors.success : view.tone === 'bad' ? colors.danger : colors.brass;

  return (
    <SafeAreaView style={styles.root} edges={['left', 'right', 'bottom']}>
      <ScrollView contentContainerStyle={styles.content}>
        <View style={styles.card}>
          <Text style={styles.heading}>Order #{pending.orderId}</Text>
          <Text style={styles.line}>Safepay (online payment)</Text>
          <Text style={styles.amount}>{formatPrice(amount)}</Text>
        </View>

        <View style={styles.status} accessibilityLiveRegion="polite">
          <Ionicons name={icon} size={40} color={color} />
          <Text style={styles.title}>{view.title}</Text>
          <Text style={styles.text}>{view.text}</Text>
          {check?.paymentStatus ? <Text style={styles.small}>Payment status: {check.paymentStatus.replace(/_/g, ' ')}</Text> : null}
        </View>

        {phase === 'starting' ? <Banner tone="info" message="Opening Safepay…" /> : null}
        {phase === 'checking' ? (
          <View style={styles.checking}>
            <ActivityIndicator color={colors.accent} />
            <Text style={styles.small}>Checking your payment with Safepay…</Text>
          </View>
        ) : null}
        {message ? <Banner tone={message.tone} message={message.text} /> : null}

        {view.canPay ? (
          <Button title={check?.status === 'pending' ? 'Open Safepay again' : check?.status === 'failed' ? 'Try the payment again' : 'Pay with Safepay'} onPress={() => void pay()} disabled={busy} loading={phase === 'starting'} />
        ) : null}
        {view.canCheck ? <Button title="Check payment status" variant="outline" onPress={() => void refresh()} disabled={busy} loading={phase === 'checking'} /> : null}
        {check?.status === 'pending' ? <Text style={styles.small}>If you have already paid, please do not pay again. Check the status instead.</Text> : null}

        {view.dismissible ? <Button title="Done" onPress={() => void dismiss()} /> : <Button title="Back to Home" variant="ghost" onPress={goHome} disabled={phase === 'starting'} />}
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: colors.sand },
  loading: { marginTop: spacing.xxl },
  content: { padding: spacing.lg, gap: spacing.lg, paddingBottom: spacing.xxl },
  card: { backgroundColor: colors.surface, borderRadius: radius.lg, padding: spacing.lg, gap: spacing.xs, ...shadows.card },
  heading: { ...typography.display, color: colors.ink },
  line: { ...typography.small, color: colors.textSecondary },
  amount: { ...typography.heading, color: colors.accentDark },
  status: { alignItems: 'center', gap: spacing.sm, backgroundColor: colors.surface, borderRadius: radius.lg, padding: spacing.xl, ...shadows.card },
  title: { ...typography.displaySmall, color: colors.ink, textAlign: 'center' },
  text: { ...typography.small, color: colors.textSecondary, textAlign: 'center' },
  small: { ...typography.caption, color: colors.textSecondary, textAlign: 'center' },
  checking: { flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: spacing.sm },
});
