import { describe, expect, it } from 'vitest';

import { parseColors } from '../index';

describe('colour options', () => {
  it('reads the colours the catalogue has, with their swatch and count', () => {
    expect(parseColors([{ value: 'Beige', label: 'Beige', hex: '#d9c9a8', count: 12 }, { value: 'Grey', label: 'Grey', hex: '#999', count: 3 }])).toEqual([
      { value: 'Beige', label: 'Beige', hex: '#d9c9a8', count: 12 },
      { value: 'Grey', label: 'Grey', hex: '#999', count: 3 },
    ]);
  });
  it('fills in what is missing and drops what is not a colour', () => {
    expect(parseColors([{ value: 'Oak' }, { value: '' }, { label: 'x' }, null, 'Red', { value: 'Teal', hex: 'javascript:1', count: 'x' }])).toEqual([
      { value: 'Oak', label: 'Oak', hex: '#BBBBBB', count: 0 },
      { value: 'Teal', label: 'Teal', hex: '#BBBBBB', count: 0 },
    ]);
  });
  it('is empty for anything that is not a list', () => {
    expect(parseColors(null)).toEqual([]);
    expect(parseColors({ value: 'Beige' })).toEqual([]);
  });
});
