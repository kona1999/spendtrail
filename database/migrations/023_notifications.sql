-- I006: notifications table for budget_breach / large_transaction / low_balance / bill_due
-- Dedup index prevents the same alert type firing more than once per day per user+key.

CREATE TABLE IF NOT EXISTS notifications (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    type        TEXT NOT NULL CHECK (type IN (
                    'budget_breach', 'large_transaction', 'low_balance', 'bill_due'
                )),
    channel     TEXT NOT NULL DEFAULT 'email',
    payload     JSONB NOT NULL DEFAULT '{}',
    dedup_key   TEXT NOT NULL,          -- e.g. "budget_breach:Food:2026-06"
    sent_at     TIMESTAMPTZ,
    read_at     TIMESTAMPTZ,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- RLS: each user sees only their own rows
ALTER TABLE notifications ENABLE ROW LEVEL SECURITY;

CREATE POLICY notifications_rls ON notifications
    USING (user_id = current_setting('app.user_id', true)::uuid);

-- Dedup: no more than one notification of a given key per user per calendar day.
-- The day is computed in UTC: `created_at::date` casts a timestamptz using the
-- session TimeZone, which is not IMMUTABLE and so is rejected in an index
-- expression. `AT TIME ZONE 'UTC'` yields a fixed-zone timestamp whose ::date
-- cast is immutable.
CREATE UNIQUE INDEX IF NOT EXISTS notifications_dedup_day
    ON notifications (user_id, dedup_key, ((created_at AT TIME ZONE 'UTC')::date));

CREATE INDEX IF NOT EXISTS notifications_user_unread
    ON notifications (user_id, read_at)
    WHERE read_at IS NULL;
