import { describe, expect, it } from 'vitest';

import {
  normalizeName,
  validateConfirm,
  validateEmail,
  validateLoginPassword,
  validateName,
  validateNewPassword,
} from '../validation';

describe('validateEmail', () => {
  it('accepts ordinary addresses, ignoring surrounding spaces', () => {
    expect(validateEmail('ayesha@example.com')).toBeNull();
    expect(validateEmail('  a.b+c@mail.example.co.uk ')).toBeNull();
  });
  it('refuses empty and malformed ones', () => {
    for (const bad of ['', '   ', 'a', 'a@b', 'a b@c.de', '@b.co', 'a@@b.co']) expect(validateEmail(bad), bad).not.toBeNull();
  });
  it('refuses an address longer than the backend allows', () => {
    expect(validateEmail(`${'a'.repeat(250)}@b.co`)).not.toBeNull();
  });
});

describe('validateLoginPassword', () => {
  it('only requires something: the rules applied when the password was chosen', () => {
    expect(validateLoginPassword('')).not.toBeNull();
    expect(validateLoginPassword('x')).toBeNull();
  });
});

describe('validateNewPassword (mirrors backend passwords.password_problem)', () => {
  it('needs 8 to 128 characters', () => {
    expect(validateNewPassword('short')).toMatch(/at least 8/);
    expect(validateNewPassword('1234567')).not.toBeNull();
    expect(validateNewPassword('12345678')).toBeNull();
    expect(validateNewPassword('abc1'.repeat(32))).toBeNull(); // 128
    expect(validateNewPassword('abc1'.repeat(32) + 'x')).toMatch(/at most 128/);
  });
  it('refuses the e-mail address as the password, in any case', () => {
    expect(validateNewPassword('User@Example.com', 'user@example.com')).toMatch(/e-mail/);
    expect(validateNewPassword('correct horse battery', 'user@example.com')).toBeNull();
  });
  it('refuses a password of fewer than three different characters', () => {
    expect(validateNewPassword('aaaaaaaaaa')).toMatch(/repetitive/);
    expect(validateNewPassword('abababababab')).toMatch(/repetitive/);
    expect(validateNewPassword('abcabcabcabc')).toBeNull();
  });
  it('has no composition rules', () => {
    expect(validateNewPassword('alllowercaseletters')).toBeNull();
    expect(validateNewPassword('')).not.toBeNull();
  });
});

describe('validateName / normalizeName (mirrors backend _clean_name)', () => {
  it('collapses spaces the way the backend stores a name', () => {
    expect(normalizeName('  Ayesha   Khan ')).toBe('Ayesha Khan');
  });
  it('needs 1 to 100 characters and no control characters', () => {
    expect(validateName('Ayesha')).toBeNull();
    expect(validateName('   ')).not.toBeNull();
    expect(validateName('x'.repeat(100))).toBeNull();
    expect(validateName('x'.repeat(101))).not.toBeNull();
    expect(validateName('A\u0000B')).not.toBeNull();
  });
});

describe('validateConfirm', () => {
  it('needs the same password twice', () => {
    expect(validateConfirm('abc12345', '')).not.toBeNull();
    expect(validateConfirm('abc12345', 'abc12346')).toMatch(/do not match/);
    expect(validateConfirm('abc12345', 'abc12345')).toBeNull();
  });
});
