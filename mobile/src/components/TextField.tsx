import { useState, type ComponentRef, type Ref } from 'react';
import { Pressable, StyleSheet, Text, TextInput, View, type TextInputProps } from 'react-native';

import { colors, MIN_TOUCH, radius, spacing, typography } from '../theme';

/** What a ref to one of these inputs points at (for focus()). */
export type TextInputHandle = ComponentRef<typeof TextInput>;

interface TextFieldProps extends Omit<TextInputProps, 'style' | 'secureTextEntry'> {
  label: string;
  error?: string | null;
  /** A password field: hidden by default, with a Show / Hide control. */
  secure?: boolean;
  inputRef?: Ref<TextInputHandle>;
}

/** A labelled input with its error under it. Labels stay above the input, never replaced by a placeholder. */
export function TextField({ label, error, secure = false, inputRef, ...input }: TextFieldProps) {
  const [shown, setShown] = useState(false);
  const hidden = secure && !shown;
  return (
    <View style={styles.wrap}>
      <Text style={styles.label}>{label}</Text>
      <View style={[styles.box, error ? styles.boxError : null]}>
        <TextInput
          {...input}
          ref={inputRef}
          style={styles.input}
          secureTextEntry={hidden}
          placeholderTextColor={colors.textMuted}
          accessibilityLabel={label}
          autoCorrect={false}
          // A hidden password stays out of the keyboard's suggestions on Android.
          {...(secure ? { autoCapitalize: 'none' as const, keyboardType: hidden ? ('default' as const) : ('visible-password' as const) } : null)}
        />
        {secure ? (
          <Pressable
            onPress={() => setShown((v) => !v)}
            accessibilityRole="button"
            accessibilityLabel={shown ? `Hide ${label.toLowerCase()}` : `Show ${label.toLowerCase()}`}
            hitSlop={8}
            style={styles.toggle}
          >
            <Text style={styles.toggleText}>{shown ? 'Hide' : 'Show'}</Text>
          </Pressable>
        ) : null}
      </View>
      {error ? (
        <Text style={styles.error} accessibilityLiveRegion="polite">
          {error}
        </Text>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { gap: spacing.xs },
  label: { ...typography.small, color: colors.text, fontWeight: '600' },
  box: {
    flexDirection: 'row',
    alignItems: 'center',
    minHeight: MIN_TOUCH,
    borderWidth: 1,
    borderColor: colors.borderStrong,
    borderRadius: radius.md,
    backgroundColor: colors.surface,
    paddingHorizontal: spacing.md,
  },
  boxError: { borderColor: colors.danger },
  input: { flex: 1, ...typography.body, color: colors.text, paddingVertical: spacing.sm },
  toggle: { minHeight: MIN_TOUCH - 8, justifyContent: 'center', paddingLeft: spacing.md },
  toggleText: { ...typography.small, color: colors.accentDark, fontWeight: '600' },
  error: { ...typography.caption, color: colors.danger },
});
