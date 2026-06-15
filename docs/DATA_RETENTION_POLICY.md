# SpendTrail — Data Retention and Disposal Policy

**Effective date:** June 11, 2026
**Owner:** Venkata Manohar Kona (Founder & Developer) — kvm1806@icloud.com
**Review cadence:** Reviewed at least annually, and whenever data-processing
practices materially change.

---

## 1. Purpose & scope

This policy describes how SpendTrail retains and disposes of personal and
financial data, in line with the data-minimization and storage-limitation
principles of GDPR (Art. 5(1)(c) and 5(1)(e)) and comparable U.S. state privacy
laws. It covers all personal and financial data SpendTrail collects or receives,
including data obtained from connected bank accounts via Plaid.

## 2. Data categories and retention periods

| Data category | Retention period |
|---|---|
| Transaction data (uploaded statements and connector-sourced, incl. Plaid) | **24 months** from the transaction date, then automatically purged |
| Derived analytics (Gold aggregates) and transaction embeddings | Tied to the underlying transactions; removed when those are purged |
| Account, debt, subscription, goal, budget and tax-tag records | Retained while the account is active; erased on account deletion |
| Connector credentials (e.g. encrypted Plaid access token) | Retained only while the connection is linked; destroyed on unlink or account deletion |
| Audit log of sensitive actions | Retained while the account is active; erased on account deletion |
| User profile (email, name, plan) | Retained while the account is active |

The transaction retention window is configurable via `DATA_RETENTION_MONTHS`
(default 24) and is enforced in code.

## 3. Automated disposal (rolling retention)

A scheduled job (`pipeline/retention.py`, run monthly via
`.github/workflows/retention.yml`) deletes transactions older than the retention
window for every user. Because `transaction_embeddings` has an
`ON DELETE CASCADE` foreign key to `transactions`, the associated pgvector
embeddings are removed in the same operation; an orphan-cleanup safety net runs
after each purge. Gold-layer aggregates are refreshed so they never reflect
purged data.

## 4. Disposal on user request (right to erasure)

A user can permanently delete their account at any time from **Settings →
Privacy & Data**. Account deletion (`pipeline/account_deletion.py`) erases data
in priority order:

1. **Upstream connector grants** are revoked first (e.g. Plaid `item_remove`),
   so access is withdrawn before the stored credential is destroyed.
2. **Cloud object storage** — raw uploaded statements (Bronze) and parsed
   files (Silver) are deleted from Azure Blob Storage.
3. **Database** — the user row is deleted; every child table
   (transactions, accounts, debts, subscriptions, budgets, goals, audit events,
   embeddings, connections, AI usage) is removed via `ON DELETE CASCADE`.
4. **Identity** — the Supabase Auth identity is deleted.

Deletion is irreversible. Partial failures in auxiliary cleanup never block the
core erasure of financial data.

## 5. Data portability

Before deletion, a user may export all data SpendTrail holds about them as a
machine-readable ZIP of JSON files (**Settings → Privacy & Data → Download my
data**), satisfying GDPR Article 20. Exports exclude stored secrets (connector
credentials are exported as metadata only).

## 6. Safeguards while data is retained

- **Encryption in transit:** TLS 1.2+ is enforced for all client traffic and for
  the application-to-database connection.
- **Encryption at rest:** the database is encrypted with AES-256; connector
  credentials are additionally encrypted at the application layer (Fernet).
- **PII minimization:** bank account and card numbers are masked to the last four
  digits before they are persisted.
- **Access control:** per-user row-level security and least-privilege database
  roles; secrets held in Azure Key Vault.
- **Auditability:** sensitive actions (logins, data exports, AI queries,
  connection link/unlink, statement upload/delete) are recorded in an
  append-only audit log.

## 7. Backups

Managed-platform backups inherit the same AES-256 encryption. Backup copies age
out on the platform's standard backup-retention schedule, after which purged and
deleted data is no longer recoverable.

## 8. Review

This policy is reviewed at least annually by the owner listed above and updated
when retention periods, data categories, or processing practices change.
