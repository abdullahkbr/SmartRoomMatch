/**
 * Which picture and icon each room card uses. Pure, so it is tested in Node.
 * The room NAMES come from the backend; this only decides how each one looks.
 * Four rooms have a photograph on the website (frontend/assets/images/rooms/);
 * the others use a real product picture from that room, or an icon.
 */
import type { Product } from '../products/types';

export const ROOM_PHOTOS: Readonly<Record<string, string>> = {
  'Living Room': './assets/images/rooms/living-room.jpg',
  Bedroom: './assets/images/rooms/bedroom.jpg',
  'Dining Room': './assets/images/rooms/dining-room.jpg',
  Outdoor: './assets/images/rooms/outdoor.jpg',
};

export const HERO_IMAGE = './assets/images/rooms/hero-living-room.jpg';
export const SCAN_PROMO_IMAGE = './assets/images/rooms/scanner-promo.jpg';

/** Ionicons names. */
export const ROOM_ICONS: Readonly<Record<string, string>> = {
  'Living Room': 'tv-outline',
  Bedroom: 'bed-outline',
  'Dining Room': 'restaurant-outline',
  Outdoor: 'leaf-outline',
  Office: 'laptop-outline',
  Kitchen: 'cafe-outline',
  Entryway: 'enter-outline',
};
export const DEFAULT_ROOM_ICON = 'home-outline';

const ORDER = ['Living Room', 'Bedroom', 'Dining Room', 'Outdoor', 'Office', 'Kitchen', 'Entryway'];

/** The usual order for the rooms the catalogue has; any other room follows alphabetically. */
export function sortRooms(names: readonly string[]): string[] {
  const rank = (n: string) => {
    const i = ORDER.indexOf(n);
    return i === -1 ? ORDER.length : i;
  };
  return [...names].sort((a, b) => rank(a) - rank(b) || a.localeCompare(b));
}

export type RoomLook =
  | { kind: 'photo'; path: string; icon: string }
  | { kind: 'product'; path: string; icon: string }
  | { kind: 'icon'; icon: string };

/** A room's photo, else the picture of a real product in it, else just its icon. */
export function roomLook(room: string, products: readonly Product[]): RoomLook {
  const icon = ROOM_ICONS[room] ?? DEFAULT_ROOM_ICON;
  const photo = ROOM_PHOTOS[room];
  if (photo) return { kind: 'photo', path: photo, icon };
  const pick = products.find((p) => p.category === room && p.stock > 0 && p.image_url.trim()) ?? products.find((p) => p.category === room && p.image_url.trim());
  if (pick) return { kind: 'product', path: pick.image_url, icon };
  return { kind: 'icon', icon };
}
