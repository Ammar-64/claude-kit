const test = require("node:test");
const assert = require("node:assert/strict");
const { SHIPPING_CENTS, subtotal, shipping, total } = require("../src/cart");

const mug = { name: "mug", priceCents: 1200, qty: 2 };
const poster = { name: "poster", priceCents: 800, qty: 1 };
const lamp = { name: "lamp", priceCents: 5000, qty: 1 };

test("subtotal multiplies price by quantity", () => {
  assert.equal(subtotal([mug]), 2400);
});

test("subtotal adds every line", () => {
  assert.equal(subtotal([mug, poster]), 3200);
});

test("an empty cart costs nothing", () => {
  assert.equal(total([]), 0);
});

test("shipping is a flat fee", () => {
  assert.equal(shipping([poster]), SHIPPING_CENTS);
});

test("total is subtotal plus shipping", () => {
  assert.equal(total([mug, poster]), 3200 + SHIPPING_CENTS);
});

test("an order above the threshold ships free", () => {
  assert.equal(shipping([lamp, poster]), 0);
});

test("an order below the threshold pays shipping", () => {
  assert.equal(shipping([mug, poster]), SHIPPING_CENTS);
});

test("an order of exactly the threshold ships free", () => {
  assert.equal(shipping([lamp]), 0);
});
