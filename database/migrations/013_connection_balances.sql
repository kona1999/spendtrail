-- Migration 013: connection balances (TC05, ADR 0002 D6)
--
-- Net-worth ledger lines emitted by balance-shaped connectors (crypto wallets
-- now; exchanges later). A connector reports a full snapshot of holdings each
-- sync, so the sync engine REPLACES this table's rows for the connection — this
-- is point-in-time current value, not history. Feeds pipeline/net_worth.py
-- (T022) as a 4th balance source alongside accounts / card_accounts / debts.
--
-- Kept separate from `transactions` deliberately: a holding's market value is
-- net worth, not spend — mixing them would double-count.

CREATE TABLE IF NOT EXISTS connection_balances (
    id             UUID          PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id        UUID          NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    connection_id  UUID          NOT NULL REFERENCES connections(id) ON DELETE CASCADE,
    external_id    TEXT          NOT NULL,          -- provider's stable id for the holding
    label          TEXT          NOT NULL,          -- e.g. "ETH (Ethereum)"
    amount         NUMERIC(20,2) NOT NULL,          -- absolute value in `currency`
    kind           VARCHAR(9)    NOT NULL,          -- 'asset' | 'liability'
    currency       VARCHAR(8)    NOT NULL DEFAULT 'USD',
    as_of          DATE,
    created_at     TIMESTAMPTZ   NOT NULL DEFAULT now(),
    updated_at     TIMESTAMPTZ   NOT NULL DEFAULT now(),

    CONSTRAINT connection_balances_kind_check   CHECK (kind IN ('asset', 'liability')),
    CONSTRAINT connection_balances_amount_nonneg CHECK (amount >= 0),
    CONSTRAINT connection_balances_uniq         UNIQUE (connection_id, external_id)
);

CREATE INDEX IF NOT EXISTS connection_balances_user_idx
    ON connection_balances (user_id, kind);

ALTER TABLE connection_balances ENABLE ROW LEVEL SECURITY;

CREATE POLICY connection_balances_user_isolation ON connection_balances
    USING (user_id = current_setting('app.user_id', true)::uuid);

INSERT INTO schema_migrations (version) VALUES ('013_connection_balances')
    ON CONFLICT DO NOTHING;
