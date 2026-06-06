-- Migration 012: external connectors (TC02, ADR 0002)
--
-- `connections` — one row per user per linked external account (Splitwise,
-- crypto wallet/exchange). Credentials are encrypted at the APP layer
-- (pipeline.crypto, Fernet) before they ever reach the DB: the column only
-- holds ciphertext. Secret-less connectors (e.g. a public crypto address)
-- leave credentials_enc NULL.
--
-- Transactions gain `external_id` + `connection_id` so continuously-polled,
-- mutable sources UPSERT by (user_id, source, external_id) on re-sync instead
-- of duplicating. Bank/manual rows leave external_id NULL and are untouched by
-- the new partial unique index.

CREATE TABLE IF NOT EXISTS connections (
    id              UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID         NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    provider        TEXT         NOT NULL,        -- 'splitwise' | 'crypto_wallet' | 'crypto_exchange'
    display_name    TEXT,                          -- user-facing label, e.g. "Coinbase (read-only)"
    status          VARCHAR(12)  NOT NULL DEFAULT 'active',
    credentials_enc TEXT,                          -- Fernet ciphertext of a JSON creds blob; NULL if none
    sync_cursor     TEXT,                          -- opaque incremental watermark (SyncResult.cursor)
    last_synced_at  TIMESTAMPTZ,
    last_error      TEXT,                          -- last sync failure message, cleared on success
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ  NOT NULL DEFAULT now(),

    CONSTRAINT connections_status_check CHECK (status IN ('active', 'paused', 'error', 'revoked'))
);

CREATE INDEX IF NOT EXISTS connections_user_idx
    ON connections (user_id, provider, status);

ALTER TABLE connections ENABLE ROW LEVEL SECURITY;

CREATE POLICY connections_user_isolation ON connections
    USING (user_id = current_setting('app.user_id', true)::uuid);

-- Connector-sourced transactions: stable provider id + owning connection.
ALTER TABLE transactions
    ADD COLUMN IF NOT EXISTS external_id   TEXT,
    ADD COLUMN IF NOT EXISTS connection_id UUID REFERENCES connections(id) ON DELETE CASCADE;

-- Upsert key for re-syncs. Partial so the millions of bank/manual rows with a
-- NULL external_id are exempt (and don't collide with each other).
CREATE UNIQUE INDEX IF NOT EXISTS transactions_source_external_uidx
    ON transactions (user_id, source, external_id)
    WHERE external_id IS NOT NULL;

-- Unlinking a connection removes its derived transactions (T011 revocation path).
CREATE INDEX IF NOT EXISTS transactions_connection_idx
    ON transactions (connection_id)
    WHERE connection_id IS NOT NULL;

INSERT INTO schema_migrations (version) VALUES ('012_connectors')
    ON CONFLICT DO NOTHING;
