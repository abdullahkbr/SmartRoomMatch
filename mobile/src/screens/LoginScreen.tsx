import { useEffect, useRef, useState } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { AuthLayout, Banner, Button, TextField, type TextInputHandle } from '../components';
import { describeAuthError, useAuth, validateEmail, validateLoginPassword } from '../auth';
import { colors, spacing, typography } from '../theme';
import type { AuthStackScreenProps } from '../types/navigation';

export function LoginScreen({ navigation, route }: AuthStackScreenProps<'Login'>) {
  const { signIn, notice } = useAuth();
  const [email, setEmail] = useState(route.params?.email ?? '');
  const [password, setPassword] = useState('');
  const [errors, setErrors] = useState<{ email?: string | null; password?: string | null }>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const passwordRef = useRef<TextInputHandle>(null);
  const mounted = useRef(true);
  useEffect(() => () => void (mounted.current = false), []);

  async function submit() {
    if (busy) return;
    const next = { email: validateEmail(email), password: validateLoginPassword(password) };
    setErrors(next);
    setFormError(null);
    if (next.email || next.password) return;
    setBusy(true);
    try {
      await signIn(email, password);
      // Signing in changes the app's state, which swaps this screen for the tabs.
    } catch (error) {
      if (mounted.current) setFormError(describeAuthError(error));
    } finally {
      if (mounted.current) setBusy(false);
    }
  }

  return (
    <AuthLayout title="Sign in" subtitle="Welcome back. Sign in to see your rooms and furniture.">
      {notice ? <Banner tone="info" message={notice} /> : null}
      {formError ? <Banner message={formError} /> : null}
      <TextField
        label="E-mail"
        value={email}
        onChangeText={setEmail}
        onBlur={() => setErrors((e) => ({ ...e, email: email ? validateEmail(email) : null }))}
        error={errors.email}
        keyboardType="email-address"
        autoCapitalize="none"
        autoComplete="email"
        textContentType="emailAddress"
        returnKeyType="next"
        onSubmitEditing={() => passwordRef.current?.focus()}
        editable={!busy}
        maxLength={254}
      />
      <TextField
        label="Password"
        value={password}
        onChangeText={setPassword}
        inputRef={passwordRef}
        error={errors.password}
        secure
        autoComplete="current-password"
        textContentType="password"
        returnKeyType="go"
        onSubmitEditing={submit}
        editable={!busy}
        maxLength={200}
      />
      <Button title="Sign in" onPress={submit} loading={busy} />
      <View style={styles.row}>
        <Text style={styles.text}>New to RoomFit?</Text>
        <Pressable onPress={() => navigation.navigate('Register')} accessibilityRole="link" hitSlop={8} disabled={busy}>
          <Text style={styles.link}>Create an account</Text>
        </Pressable>
      </View>
    </AuthLayout>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', justifyContent: 'center', gap: spacing.sm, flexWrap: 'wrap' },
  text: { ...typography.small, color: colors.textSecondary },
  link: { ...typography.small, color: colors.accentDark, fontWeight: '700' },
});
