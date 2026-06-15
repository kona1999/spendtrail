-- I013: multi-currency support — store raw currency + original amount on transactions.
-- The `amount` column stays normalised to the user's base currency (USD by default).
ALTER TABLE transactions
    ADD COLUMN IF NOT EXISTS currency_code   TEXT NOT NULL DEFAULT 'USD',
    ADD COLUMN IF NOT EXISTS amount_original NUMERIC(15, 4);

-- Index speeds up analytics queries that group by currency
CREATE INDEX IF NOT EXISTS transactions_currency_idx ON transactions (user_id, currency_code);
