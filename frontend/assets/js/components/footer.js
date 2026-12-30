import { logoLockup } from "./logo.js";
/** footer.js — shared footer component. */
export function renderFooter(depth = "root") {
  const b = depth === "pages" ? "../" : "";
  const shop = (cat) =>
    `${b}pages/products.html?category=${encodeURIComponent(cat).replace(/%20/g, "+")}`;
  return `
    <footer class="footer">
      <div class="container">
        <div class="footer__grid">
          <div class="footer__brand">
            ${logoLockup(`${b}index.html`, { size: 28, className: "brandmark--footer" })}
            <p>RoomFit helps you choose furniture for the room you actually have.
               Upload a photo of your space, see what fits, and shop pieces at their real size.</p>
          </div>

          <nav class="footer__col" aria-label="Footer navigation">
            <h4>Explore</h4>
            <ul>
              <li><a href="${b}index.html">Home</a></li>
              <li><a href="${b}pages/products.html">Shop all furniture</a></li>
              <li><a href="${b}index.html#rooms">Shop by room</a></li>
              <li><a href="${b}pages/scanner.html">Room scanner</a></li>
            </ul>
          </nav>

          <div class="footer__col">
            <h4>Rooms</h4>
            <ul>
              <li><a href="${shop("Living Room")}">Living Room</a></li>
              <li><a href="${shop("Bedroom")}">Bedroom</a></li>
              <li><a href="${shop("Dining Room")}">Dining Room</a></li>
              <li><a href="${shop("Office")}">Office</a></li>
              <li><a href="${shop("Outdoor")}">Outdoor</a></li>
            </ul>
          </div>

          <div class="footer__col">
            <h4>Help</h4>
            <ul>
              <li><a href="${b}pages/track-order.html">Track your order</a></li>
              <li><a href="${b}pages/checkout.html">Checkout</a></li>
              <li><a href="${b}pages/about.html">About the project</a></li>
              <li><a href="${b}pages/credits.html">Credits &amp; licences</a></li>
            </ul>
          </div>
        </div>

        <div class="footer__bottom">
          <p>© 2026 RoomFit</p>
          <p>Final Year Project — COMSATS University Islamabad, Abbottabad Campus</p>
        </div>
      </div>
    </footer>`;
}
