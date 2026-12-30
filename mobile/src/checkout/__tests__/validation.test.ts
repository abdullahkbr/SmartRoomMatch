import { describe, expect, it } from 'vitest';

import { isValid, phoneDigits, validateAddress, validateCheckout, validateFullName, validatePhone } from '../validation';
import { goodValues } from './helpers';

describe('checkout form validation', () => {
  it('accepts good details', () => {
    expect(validateCheckout(goodValues)).toEqual({});
    expect(isValid(validateCheckout(goodValues))).toBe(true);
  });
  it('reports every bad field with a clear message', () => {
    const e = validateCheckout({ name: ' ', email: 'nope', phone: '123', address: 'short' });
    expect(Object.keys(e).sort()).toEqual(['address', 'email', 'name', 'phone']);
    expect(e.name).toBe('Enter your full name.');
    expect(e.email).toBe('Enter a valid e-mail address.');
    expect(e.phone).toMatch(/at least 10 digits/);
    expect(e.address).toMatch(/full delivery address/);
    expect(isValid(e)).toBe(false);
  });
  it('names: 2 to 100 characters, spaces collapsed', () => {
    expect(validateFullName('A')).not.toBeNull();
    expect(validateFullName('  Al ')).toBeNull();
    expect(validateFullName('x'.repeat(101))).not.toBeNull();
  });
  it('phone: counts digits, allows + and spaces, refuses letters and too many digits', () => {
    expect(validatePhone('+92 300-1234567')).toBeNull();
    expect(validatePhone('0300123456')).toBeNull();
    expect(validatePhone('030012345')).not.toBeNull();
    expect(validatePhone('0300123456a')).toMatch(/digits only/);
    expect(validatePhone('1'.repeat(16))).toMatch(/at most 15/);
    expect(phoneDigits('+92 (300) 123-4567')).toBe('923001234567');
  });
  it('address: at least 10 characters after trimming', () => {
    expect(validateAddress('          x')).not.toBeNull();
    expect(validateAddress('House 1, Lahore')).toBeNull();
    expect(validateAddress('x'.repeat(501))).not.toBeNull();
  });
  it('rejects an e-mail the backend would refuse', () => {
    for (const bad of ['', 'a@b', 'a b@c.com', '@c.com']) expect(validateCheckout({ ...goodValues, email: bad }).email).toBeTruthy();
  });
});
