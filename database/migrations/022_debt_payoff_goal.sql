-- Migration 022: debt_payoff goal type
-- Adds linked_debt_id FK to savings_goals so a goal can be pinned to a specific debt.
-- No CHECK constraint on goal_type (it's VARCHAR(20)) — debt_payoff is valid as-is.
-- Idempotent: IF NOT EXISTS guards.

ALTER TABLE savings_goals
    ADD COLUMN IF NOT EXISTS linked_debt_id UUID
        REFERENCES debts(id) ON DELETE SET NULL;
