import { useEffect, useRef, useState } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { AuthLayout, Banner, Button, TextField, type TextInputHandle } from '../components';
import {
  describeAuthError,
  normalizeName,
  useAuth,
  validateConfirm,
  validateEmail,
  validateName,
  validateNewPassword,
} from '../auth';
import { colors, spacing, typography } from '../theme';
import type { AuthStackScreenProps } from '../types/navigation';

type Errors = { name?: string | null; email?: string | null; password?: string | null; confirm?: string | null };

export function RegisterScreen({ navigation }: AuthStackScreenProps<'Register'>) {
  const { register } = useAuth();
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [errors, setErrors] = useState<Errors>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const emailRef = useRef<TextInputHandle>(null);
  const passwordRef = useRef<TextInputHandle>(null);
  const confirmRef = useRef<TextInputHandle>(null);
  const mounted = useRef(true);
  useEffect(() => () => void (mounted.current = false), []);

  async function submit() {
    if (busy) return;
    const next: Errors = {
      name: validateName(name),
      email: validateEmail(email),
      password: validateNewPassword(password, email),
      confirm: validateConfirm(password, confirm),
    };
    setErrors(next);
    setFormError(null);
    if (Object.values(next).some(Boolean)) return;
    setBusy(true);
    try {
      await register({ name: normalizeName(name), email, password });
      // A new account is signed in at once; the app swaps this screen for the tabs.
    } catch (error) {
      if (mounted.current) setFormError(describeAuthError(error));
    } finally {
      if (mounted.current) setBusy(false);
    }
  }

  return (
    <AuthLayout title="Create your account" subtitle="Save your rooms and favourites on this phone and anywhere you sign in.">
      {formError ? <Banner message={formError} /> : null}
      <TextField
        label="Name"
        value={name}
        onChangeText={setName}
        onBlur={() => setErrors((e) => ({ ...e, name: name ? validateName(name) : null }))}
        error={errors.name}
        autoCapitalize="words"
        autoComplete="name"
        textContentType="name"
        returnKeyType="next"
        onSubmitEditing={() => emailRef.current?.focus()}
        editable={!busy}
        maxLength={100}
      />
      <TextField
        label="E-mail"
        value={email}
        onChangeText={setEmail}
        inputRef={emailRef}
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
        onBlur={() => setErrors((e) => ({ ...e, password: password ? validateNewPassword(password, email) : null }))}
        error={errors.password}
        secure
        autoComplete="new-password"
        textContentType="newPassword"
        returnKeyType="next"
        onSubmitEditing={() => confirmRef.current?.focus()}
        editable={!busy}
        maxLength={200}
      />
      <Text style={styles.hint}>At least 8 characters. A few random words work well.</Text>
      <TextField
        label="Confirm password"
        value={confirm}
        onChangeText={setConfirm}
        inputRef={confirmRef}
        error={errors.confirm}
        secure
        autoComplete="new-password"
        textContentType="newPassword"
        returnKeyType="go"
        onSubmitEditing={submit}
        editable={!busy}
        maxLength={200}
      />
      <Button title="Create account" onPress={submit} loading={busy} />
      <View style={styles.row}>
        <Text style={styles.text}>Already have an account?</Text>
        <Pressable onPress={() => navigation.navigate('Login')} accessibilityRole="link" hitSlop={8} disabled={busy}>
          <Text style={styles.link}>Sign in</Text>
        </Pressable>
      </View>
    </AuthLayout>
  );
}

const styles = StyleSheet.create({
  hint: { ...typography.caption, color: colors.textSecondary, marginTop: -spacing.sm },
  row: { flexDirection: 'row', justifyContent: 'center', gap: spacing.sm, flexWrap: 'wrap' },
  text: { ...typography.small, color: colors.textSecondary },
  link: { ...typography.small, color: colors.accentDark, fontWeight: '700' },
});
