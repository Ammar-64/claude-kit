-- Adds the shipping column and removes the table the old checkout wrote to.
ALTER TABLE orders ADD COLUMN shipping_cents integer NOT NULL DEFAULT 0;
DROP TABLE legacy_orders;
