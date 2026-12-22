// Cart totals for the demo shop. Money is integer cents, never floats.
const SHIPPING_CENTS = 499;
const FREE_SHIPPING_FROM_CENTS = 5000;

function subtotal(items) {
  return items.reduce((sum, item) => sum + item.priceCents * item.qty, 0);
}

function shipping(items) {
  if (items.length === 0) return 0;
  return subtotal(items) > FREE_SHIPPING_FROM_CENTS ? 0 : SHIPPING_CENTS;
}

function total(items) {
  return subtotal(items) + shipping(items);
}

module.exports = { SHIPPING_CENTS, FREE_SHIPPING_FROM_CENTS, subtotal, shipping, total };
