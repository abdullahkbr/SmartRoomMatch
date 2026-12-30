/**
 * RoomFit colours, taken from the website's CSS variables (frontend/assets/css/main.css :root):
 * warm off-white ground, olive accent. Where the website uses a variable, its name is noted.
 */
export const colors = {
  background: '#f7f6f2', // --bg
  backgroundAlt: '#efede7', // --bg-alt
  surface: '#ffffff', // --card
  text: '#252525', // --text
  textSecondary: '#747474', // --text-2
  textMuted: '#9a9a93', // --text-3
  accent: '#727b61', // --accent (olive)
  accentDark: '#5e664f', // --accent-dark
  accentSoft: 'rgba(114, 123, 97, 0.12)', // --accent-soft
  border: '#e7e5df', // --border
  borderStrong: '#d9d6ce', // --border-strong
  danger: '#b5543c', // --danger
  success: '#5e7f4a', // --success
  onAccent: '#ffffff',

  // Premium palette (Task 8B). Additive: the values above are unchanged.
  sand: '#f3ede2', // warm sand surface
  sandDeep: '#e7dcc8', // pressed / placeholder sand
  ink: '#2a2f24', // deep olive-charcoal: headings and dark overlays
  inkSoft: '#4a5040', // secondary text on sand
  brass: '#a98b55', // muted brass accent
  brassSoft: 'rgba(169, 139, 85, 0.16)',
  offWhite: '#fbf9f4',
  scrim: 'rgba(30, 34, 24, 1)', // base of the image overlays
} as const;

export type ColorName = keyof typeof colors;
