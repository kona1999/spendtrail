-- I008: transaction splits — allocate one transaction across multiple categories.
-- Deleting the parent transaction cascades to all its splits (FK + ON DELETE CASCADE).

CREATE TABLE IF NOT EXISTS transaction_splits (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    transaction_id  UUID NOT NULL REFERENCES transactions(id) ON DELETE CASCADE,
    user_id         UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    amount          NUMERIC(12, 2) NOT NULL CHECK (amount > 0),
    category        TEXT NOT NULL DEFAULT 'Misc',
    sub_category    TEXT NOT NULL DEFAULT '',
    note            TEXT NOT NULL DEFAULT '',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE transaction_splits ENABLE ROW LEVEL SECURITY;

CREATE POLICY transaction_splits_rls ON transaction_splits
    USING (user_id = current_setting('app.user_id', true)::uuid);

CREATE INDEX IF NOT EXISTS transaction_splits_txn_id
    ON transaction_splits (transaction_id);
