CREATE TABLE orders (
  id            bigserial PRIMARY KEY,
  customer      text NOT NULL,
  subtotal_cents integer NOT NULL CHECK (subtotal_cents >= 0),
  created_at    timestamptz NOT NULL DEFAULT now()
);
