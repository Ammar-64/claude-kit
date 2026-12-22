# Free shipping over 50.00

## Goal
Orders with a subtotal of 50.00 or more ship free. Smaller orders keep the flat fee.

## Behaviour
- `shipping(items)` returns `0` when `subtotal(items)` is 5000 cents or more.
- Otherwise it returns `SHIPPING_CENTS`, as today.
- The threshold is a named constant in `src/cart.js`, exported for the tests.

## Limits
- Change `src/cart.js` and `test/cart.test.js` only.
- No new dependencies. No database change.
- Money stays in integer cents.

## Edge cases
- A subtotal of exactly 5000 ships free.
- An empty cart still costs 0 in total.
- The threshold looks at the subtotal, before shipping is added.

## Done when
- `npm test` passes, with one test each for above, below and exactly at the threshold.

## Guesses to confirm
- The threshold is the same for every country.
