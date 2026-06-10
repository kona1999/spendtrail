-- Migration 016: Plaid item_id + pending_expiration status (P004)
--
-- plaid_item_id: the Plaid item_id for plaid_bank connections, stored
-- unencrypted so webhook handlers can locate the connection by item_id
-- without decrypting every credentials blob.
--
-- pending_expiration: Plaid sends ITEM → PENDING_EXPIRATION before a session
-- fully expires (LOGIN_REQUIRED). Surfaces in the UI as a "Reconnect soon" warning.

ALTER TABLE connections
    ADD COLUMN IF NOT EXISTS plaid_item_id TEXT;

CREATE INDEX IF NOT EXISTS connections_plaid_item_id_idx
    ON connections (plaid_item_id)
    WHERE plaid_item_id IS NOT NULL;

ALTER TABLE connections
    DROP CONSTRAINT IF EXISTS connections_status_check;

ALTER TABLE connections
    ADD CONSTRAINT connections_status_check
    CHECK (status IN ('active', 'paused', 'error', 'pending_expiration', 'revoked'));
