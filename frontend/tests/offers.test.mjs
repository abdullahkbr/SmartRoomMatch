import { test } from "node:test";
import assert from "node:assert/strict";

import { applyOffers, applyQuote, offersById, priceHtml, totals } from "../assets/js/utils/offers.js";

const cartItems = [
  { id: 7, name: "Sofa", price: 50000, quantity: 2 },
  { id: "8", name: "Bed", price: 80000, quantity: 1 },
];
const offers = offersById([{ product_id: 7, original_price: 50000, sale_price: 40000, label: "20% OFF" }]);

test("only discounted items change, and the stored cart is untouched", () => {
  const priced = applyOffers(cartItems, offers);
  assert.deepEqual([priced[0].price, priced[0].original_price, priced[1].price], [40000, 50000, 80000]);
  assert.equal(cartItems[0].price, 50000);
  assert.equal("original_price" in priced[1], false);
});

test("totals show the saving", () => {
  assert.deepEqual(totals(applyOffers(cartItems, offers)), { subtotal: 180000, total: 160000, discount: 20000 });
  assert.deepEqual(totals(cartItems), { subtotal: 180000, total: 180000, discount: 0 });
});

test("paisa add up exactly", () => {
  const items = [{ id: 1, price: 0.1, quantity: 1 }, { id: 2, price: 0.2, quantity: 1 }];
  assert.equal(totals(items).total, 0.3);
});

test("the server's quote replaces a stale stored price", () => {
  const quote = { lines: [{ product_id: 8, price: 75000, original_price: 75000 }, { product_id: 7, price: 45000, original_price: 50000 }] };
  const priced = applyQuote(cartItems, quote);
  assert.deepEqual([priced[0].price, priced[0].original_price], [45000, 50000]);
  assert.deepEqual([priced[1].price, priced[1].original_price], [75000, undefined]);
});

test("a struck-through price appears only for a real reduction", () => {
  assert.equal(priceHtml(50000), "Rs. 50,000");
  assert.equal(priceHtml(50000, 50000), "Rs. 50,000");
  assert.match(priceHtml(40000, 50000), /<s class="price-was">Rs\. 50,000<\/s>.*Rs\. 40,000/);
});

test("a missing or broken list means no offers", () => {
  assert.equal(offersById(null).size, 0);
  assert.equal(offersById([{ product_id: 1 }]).size, 0);
});
