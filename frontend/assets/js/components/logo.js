/** RoomFit brand mark (formerly SmartRoomMatch). */

/** The mark on its own. `size` is the square edge in px. */
export function logoMark(size = 30) {
  return `
    <svg class="brandmark__glyph" width="${size}" height="${size}" viewBox="0 0 32 32"
         fill="none" role="img" aria-label="RoomFit" focusable="false">
      <!-- The scan: four brackets framing the room. -->
      <g class="brandmark__scan" stroke="currentColor" stroke-width="2.4"
         stroke-linecap="round" stroke-linejoin="round">
        <path d="M3.2 10.6V5.9A2.7 2.7 0 0 1 5.9 3.2h4.7"/>
        <path d="M21.4 3.2h4.7a2.7 2.7 0 0 1 2.7 2.7v4.7"/>
        <path d="M28.8 21.4v4.7a2.7 2.7 0 0 1-2.7 2.7h-4.7"/>
        <path d="M10.6 28.8H5.9a2.7 2.7 0 0 1-2.7-2.7v-4.7"/>
      </g>
      <!-- The match: the piece that belongs there. -->
      <g class="brandmark__piece" fill="currentColor">
        <rect x="10.4" y="11.5" width="11.2" height="5.9" rx="2.2"/>
        <rect x="7.4" y="16.1" width="17.2" height="5.5" rx="2.3"/>
      </g>
      <g class="brandmark__piece" stroke="currentColor" stroke-width="1.8" stroke-linecap="round">
        <path d="M10.2 21.8v2.1M21.8 21.8v2.1"/>
      </g>
    </svg>`;
}

/** Mark plus wordmark, as one link. */
export function logoLockup(href, { size = 30, className = "" } = {}) {
  return `
    <a href="${href}" class="brandmark ${className}" aria-label="RoomFit — home">
      ${logoMark(size)}
      <span class="brandmark__word">Room<span class="logo-accent">Fit</span></span>
    </a>`;
}
