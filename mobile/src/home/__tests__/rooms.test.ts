import { describe, expect, it } from 'vitest';

import type { Product } from '../../products/types';
import { parseProduct } from '../../products/view';
import { HERO_IMAGE, ROOM_ICONS, ROOM_PHOTOS, SCAN_PROMO_IMAGE, roomLook, sortRooms } from '../rooms';

const product = (id: number, category: string, stock = 3, image = `./assets/thumbnails/x/${id}.png`): Product =>
  ({ ...(parseProduct({ id, name: `P${id}`, price: 10, category, stock, image_url: image }) as Product) });

describe('sortRooms', () => {
  it('puts the seven catalogue rooms in the usual order', () => {
    expect(sortRooms(['Bedroom', 'Entryway', 'Kitchen', 'Living Room', 'Office', 'Outdoor', 'Dining Room'])).toEqual(['Living Room', 'Bedroom', 'Dining Room', 'Outdoor', 'Office', 'Kitchen', 'Entryway']);
  });
  it('keeps an unknown room, after the known ones, and does not change its input', () => {
    const input = ['Zeta', 'Alpha', 'Kitchen', 'Bedroom'];
    expect(sortRooms(input)).toEqual(['Bedroom', 'Kitchen', 'Alpha', 'Zeta']);
    expect(input[0]).toBe('Zeta');
  });
});

describe('roomLook', () => {
  it('uses the website photograph for the four rooms that have one', () => {
    for (const room of ['Living Room', 'Bedroom', 'Dining Room', 'Outdoor']) {
      expect(roomLook(room, [])).toMatchObject({ kind: 'photo', path: ROOM_PHOTOS[room] });
    }
  });
  it('uses a real in-stock product picture for a room without a photograph', () => {
    const look = roomLook('Office', [product(1, 'Bedroom'), product(2, 'Office', 0), product(3, 'Office', 5)]);
    expect(look).toMatchObject({ kind: 'product', path: './assets/thumbnails/x/3.png' });
  });
  it('falls back to an out-of-stock product, then to an icon', () => {
    expect(roomLook('Kitchen', [product(2, 'Kitchen', 0)])).toMatchObject({ kind: 'product' });
    expect(roomLook('Kitchen', [product(2, 'Kitchen', 3, '  ')])).toEqual({ kind: 'icon', icon: ROOM_ICONS.Kitchen });
    expect(roomLook('Entryway', [])).toEqual({ kind: 'icon', icon: ROOM_ICONS.Entryway });
    expect(roomLook('Atrium', [])).toEqual({ kind: 'icon', icon: 'home-outline' });
  });
  it('names website image files that exist on the site', () => {
    expect([HERO_IMAGE, SCAN_PROMO_IMAGE, ...Object.values(ROOM_PHOTOS)].every((p) => /^\.\/assets\/images\/rooms\/[a-z-]+\.jpg$/.test(p))).toBe(true);
  });
});
