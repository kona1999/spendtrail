-- I012: user category corrections — training data for per-user ML categorizer
CREATE TABLE IF NOT EXISTS user_corrections (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id          UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    transaction_id   UUID REFERENCES transactions(id) ON DELETE SET NULL,
    description      TEXT NOT NULL,
    original_category   TEXT NOT NULL,
    corrected_category  TEXT NOT NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE user_corrections ENABLE ROW LEVEL SECURITY;

CREATE POLICY user_corrections_isolation ON user_corrections
    USING (user_id::text = current_setting('app.user_id', true));

CREATE INDEX IF NOT EXISTS user_corrections_user_idx ON user_corrections (user_id);
