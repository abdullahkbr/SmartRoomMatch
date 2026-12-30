import { useRef, useState } from 'react';
import { StyleSheet, Text, View } from 'react-native';

import { api } from '../api';
import { isApiError } from '../api/errors';
import { changePassword, renameCustomer } from '../account/api';
import { describeAuthError, normalizeName, useAuth, validateConfirm, validateName, validateNewPassword } from '../auth';
import { Banner, Button, Screen, TextField } from '../components';
import { colors, radius, spacing, typography } from '../theme';
import type { RootStackScreenProps } from '../types/navigation';

type Notice = { text: string; tone: 'error' | 'info' };

/**
 * The account settings the backend really has: the display name and the password. The e-mail is
 * shown but cannot be changed, and there is no account deletion or preference setting to offer.
 * Nothing changes on screen until the server confirms it; passwords are never stored.
 */
export function AccountSettingsScreen(_props: RootStackScreenProps<'AccountSettings'>) {
  const { customer, updateCustomer } = useAuth();

  const [name, setName] = useState(customer?.name ?? '');
  const [nameError, setNameError] = useState<string | null>(null);
  const [nameNotice, setNameNotice] = useState<Notice | null>(null);
  const [savingName, setSavingName] = useState(false);
  const savingNameRef = useRef(false);

  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const [confirm, setConfirm] = useState('');
  const [errors, setErrors] = useState<{ current?: string; next?: string; confirm?: string }>({});
  const [pwNotice, setPwNotice] = useState<Notice | null>(null);
  const [savingPw, setSavingPw] = useState(false);
  const savingPwRef = useRef(false);

  if (!customer) return null;
  const unchanged = normalizeName(name) === customer.name;

  const saveName = async () => {
    if (savingNameRef.current) return;
    const problem = validateName(name);
    setNameError(problem);
    setNameNotice(null);
    if (problem || unchanged) return;
    savingNameRef.current = true;
    setSavingName(true);
    try {
      const updated = await renameCustomer(api, normalizeName(name));
      updateCustomer(updated); // shown everywhere only after the server confirmed it
      setName(updated.name);
      setNameNotice({ text: 'Your name has been updated.', tone: 'info' });
    } catch (e) {
      setNameNotice({ text: `Could not update your name: ${describeAuthError(e)}`, tone: 'error' });
    } finally {
      savingNameRef.current = false;
      setSavingName(false);
    }
  };

  const savePassword = async () => {
    if (savingPwRef.current) return;
    const found = {
      current: current ? undefined : 'Enter your current password.',
      next: validateNewPassword(next, customer.email) ?? undefined,
      confirm: validateConfirm(next, confirm) ?? undefined,
    };
    setErrors(found);
    setPwNotice(null);
    if (found.current || found.next || found.confirm) return;
    savingPwRef.current = true;
    setSavingPw(true);
    try {
      await changePassword(api, current, next);
      setCurrent('');
      setNext('');
      setConfirm('');
      setPwNotice({ text: 'Your password has been changed. Your other devices have been signed out.', tone: 'info' });
    } catch (e) {
      if (isApiError(e) && e.status === 403) setErrors({ current: e.message });
      else if (isApiError(e) && e.status === 422) setErrors({ next: e.message });
      else setPwNotice({ text: `Could not change your password: ${describeAuthError(e)}`, tone: 'error' });
    } finally {
      savingPwRef.current = false;
      setSavingPw(false);
    }
  };

  return (
    <Screen>
      <View style={styles.card}>
        <Text style={styles.heading} accessibilityRole="header">
          Profile
        </Text>
        <TextField label="Name" value={name} onChangeText={(t) => { setName(t); setNameError(null); setNameNotice(null); }} maxLength={100} autoComplete="name" error={nameError} />
        <View style={styles.readonly}>
          <Text style={styles.label}>E-mail</Text>
          <Text style={styles.value}>{customer.email}</Text>
          <Text style={styles.note}>Your e-mail is your sign-in and cannot be changed here.</Text>
        </View>
        {nameNotice ? <Banner message={nameNotice.text} tone={nameNotice.tone} /> : null}
        <Button title="Save name" onPress={() => void saveName()} loading={savingName} disabled={unchanged} />
      </View>

      <View style={styles.card}>
        <Text style={styles.heading} accessibilityRole="header">
          Change password
        </Text>
        <TextField label="Current password" value={current} onChangeText={(t) => { setCurrent(t); setErrors((e) => ({ ...e, current: undefined })); }} secure maxLength={200} autoComplete="current-password" error={errors.current} />
        <TextField label="New password" value={next} onChangeText={(t) => { setNext(t); setErrors((e) => ({ ...e, next: undefined })); }} secure maxLength={128} autoComplete="new-password" error={errors.next} />
        <TextField label="Confirm new password" value={confirm} onChangeText={(t) => { setConfirm(t); setErrors((e) => ({ ...e, confirm: undefined })); }} secure maxLength={128} autoComplete="new-password" error={errors.confirm} />
        <Text style={styles.note}>Changing your password signs out your other devices. This phone stays signed in.</Text>
        {pwNotice ? <Banner message={pwNotice.text} tone={pwNotice.tone} /> : null}
        <Button title="Change password" onPress={() => void savePassword()} loading={savingPw} />
      </View>
    </Screen>
  );
}

const styles = StyleSheet.create({
  card: { backgroundColor: colors.surface, borderRadius: radius.lg, borderWidth: 1, borderColor: colors.border, padding: spacing.xl, gap: spacing.md },
  heading: { ...typography.subheading, color: colors.text },
  readonly: { gap: 2 },
  label: { ...typography.small, color: colors.text, fontWeight: '600' },
  value: { ...typography.body, color: colors.text },
  note: { ...typography.caption, color: colors.textSecondary },
});
