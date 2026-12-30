/** The tile shown when a product image will not load. */

const SVG = `<svg xmlns="http://www.w3.org/2000/svg" width="400" height="400">
  <rect width="400" height="400" fill="#f2efea"/>
  <path d="M150 230h100v60H150z M165 200h70v30h-70z" fill="#e0d9cf"/>
  <text x="200" y="330" text-anchor="middle" font-family="system-ui,sans-serif"
        font-size="16" fill="#a89e91">Image unavailable</text>
</svg>`;

export const PLACEHOLDER_IMG =
  "data:image/svg+xml;charset=utf-8," + encodeURIComponent(SVG);
