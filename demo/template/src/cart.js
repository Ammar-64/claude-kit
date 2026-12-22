// Cart totals for the demo shop. Money is integer cents, never floats.
const SHIPPING_CENTS = 499;

function subtotal(items) {
  return items.reduce((sum, item) => sum + item.priceCents * item.qty, 0);
}

function shipping(items) {
  return items.length === 0 ? 0 : SHIPPING_CENTS;
}

function total(items) {
  return subtotal(items) + shipping(items);
}

module.exports = { SHIPPING_CENTS, subtotal, shipping, total };
