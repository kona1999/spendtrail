# Data Encryption — At Rest and In Transit

This doc inventories every place SpendTrail data is protected, the
mechanism doing the protection, and what changes if you move to a
different platform.

The short answer: **on Azure Database for PostgreSQL Flexible Server
(and on GCP Cloud SQL for PostgreSQL), every byte on disk is encrypted
by default with AES-256.** You get this for free; you do not need to
configure pgcrypto, dm-crypt, LUKS, or anything else. T014 is mostly
about documenting that fact and closing the smaller gaps around it.

---

## Threat model

| Threat                                | Defence                                    | Status |
|---------------------------------------|--------------------------------------------|--------|
| Lost / stolen disk from datacenter    | Platform disk encryption                   | ✅     |
| Eavesdropping on the wire             | TLS to Postgres (enforced at runtime)      | ✅     |
| Disgruntled DBA reads `users.mobile`  | Application-side Fernet encryption         | ✅     |
| Disgruntled DBA reads `users.email`   | None — plaintext column                    | ⚠️     |
| Disgruntled DBA reads transactions    | RLS limits *application* access; not DBA   | ⚠️     |
| Backup tape stolen                    | Platform backup encryption (AES-256)       | ✅     |
| Credentials leaked → cross-user read  | Row-Level Security on user data tables     | ✅     |
| Bank card numbers in PDFs             | `pipeline/masker.py` → last-4 only         | ✅     |
| Logs leak PII                         | structlog redaction + Sentry SEND_PII off  | ✅     |

The ⚠️ rows are deliberate trade-offs. Encrypting `email` breaks the
unique-key lookup pattern used by the auth layer; encrypting
`transactions.description` breaks the materialized views that group by
merchant. Both are revisitable later (see "Future work").

---

## Encryption layer-by-layer

### 1. Disk — automatic on managed Postgres

| Platform                                 | Method                          | Customer-managed key option |
|------------------------------------------|---------------------------------|------------------------------|
| Azure DB for PostgreSQL Flexible Server  | AES-256 service-managed key     | Yes — Azure Key Vault BYOK  |
| GCP Cloud SQL for PostgreSQL             | AES-256 Google-managed key      | Yes — Cloud KMS CMEK         |
| AWS RDS for PostgreSQL                   | AES-256 service-managed key     | Yes — KMS CMK                |
| Self-hosted on a VM                      | Whatever the VM disk uses       | dm-crypt / LUKS yourself     |

Verification on Azure:

```bash
az postgres flexible-server show \
    --name spendtrail-pg --resource-group spendtrail-rg \
    --query "dataEncryption"
# {"type": "SystemManaged"}
```

For HIPAA / SOC 2 / ISO 27001 audits the line item you cite is the
platform's compliance statement: "all data is encrypted at rest using
AES-256 with [service|customer]-managed keys." No code change in
SpendTrail is needed to satisfy it.

### 2. Backups

Automatic snapshots inherit the same disk encryption. Long-term archives
that you copy off-platform (e.g. `pg_dump` to Azure Blob) inherit the
encryption of the destination bucket — make sure that's also enabled
(it is, by default, on Azure Blob and GCS).

### 3. In transit — TLS to Postgres (enforced at runtime)

`database/connection.py` refuses to start if the connection URL points
to a non-local host without `sslmode=require` (or stricter). To override
in the rare case of a fully private network, set `DB_REQUIRE_SSL=false`.

Acceptable values for `sslmode`:
- `require` — encrypts, doesn't verify cert chain
- `verify-ca` — verifies the cert was signed by a known CA
- `verify-full` — also checks the hostname (strongest; recommended)

Connection string examples:

```bash
# Azure DB for PostgreSQL
AZURE_POSTGRES_URL=postgresql://spendtrail_app:pass@spendtrail-pg.postgres.database.azure.com:5432/spendtrail?sslmode=require

# GCP Cloud SQL (with Cloud SQL Proxy)
AZURE_POSTGRES_URL=postgresql://spendtrail_app:pass@127.0.0.1:5432/spendtrail
DB_REQUIRE_SSL=false   # proxy provides TLS already

# Local development
AZURE_POSTGRES_URL=postgresql://postgres:pass@localhost:5432/spendtrail
# No sslmode needed; localhost bypasses the check.
```

### 4. Application-side column encryption

The `users.mobile_encrypted` column is encrypted with Fernet (AES-128-CBC
+ HMAC-SHA256) using the key in `APP_ENCRYPTION_KEY`. The DB only sees
ciphertext; even a DBA with `SELECT *` cannot read mobile numbers
without that key.

> **Naming note**: the env var used to be called `PGCRYPTO_KEY`, but the
> code uses Fernet (from the `cryptography` library), not PostgreSQL's
> `pgcrypto` extension. The new name is `APP_ENCRYPTION_KEY`. The old
> name still works with a deprecation warning — rename it in your `.env`
> at your leisure.

### 5. PII scrubbing before persist

`pipeline/masker.py` rewrites raw PDF text before it ever reaches the
Silver layer:

- account numbers → last 4 digits only
- card numbers → last 4 digits only
- account holder name → blanked

This is *prevention*, not encryption — the goal is that the unmaskable
parts of the data never enter the database in the first place. See
`config/masking.yaml` for the active rules.

### 6. Logs and error reports

- `core/logging.py` emits structured JSON; no raw PDF text is logged.
- `core/sentry.py` defaults to `SENTRY_SEND_PII=false`, so the email
  field is never attached to Sentry events unless you flip it on.

---

## Key management

### Where the key lives

`APP_ENCRYPTION_KEY` is a 32+ character random string in `.env` (dev) or
the platform's secret store (production). **Never commit it to git.**

- Azure App Service: *Configuration → Application settings → Add* with
  *Deployment slot setting* unchecked. App Service stores it encrypted
  with the platform's master key.
- GCP Cloud Run: `gcloud run services update --set-secrets ...`
  backed by Secret Manager.

### Rotating the key (Fernet)

Because Fernet uses authenticated encryption, you cannot decrypt
ciphertext with a different key. Rotation must be a re-encrypt pass:

```python
# scripts/rotate_app_key.py  (sketch — not committed)
import os
from cryptography.fernet import Fernet
from database.connection import get_conn
from database.repos.user_repo import _fernet  # uses old key
from sqlalchemy import text

OLD_KEY = os.environ["APP_ENCRYPTION_KEY_OLD"]
NEW_KEY = os.environ["APP_ENCRYPTION_KEY_NEW"]

# 1. Build both Fernet instances
import hashlib, base64
def _f(k): return Fernet(base64.urlsafe_b64encode(hashlib.sha256(k.encode()).digest()))
fold, fnew = _f(OLD_KEY), _f(NEW_KEY)

# 2. Re-encrypt every mobile in place
with get_conn() as conn:
    rows = conn.execute(text("SELECT id, mobile_encrypted FROM users "
                             "WHERE mobile_encrypted IS NOT NULL")).fetchall()
    for r in rows:
        plain = fold.decrypt(r.mobile_encrypted.encode())
        new_ct = fnew.encrypt(plain).decode()
        conn.execute(
            text("UPDATE users SET mobile_encrypted = :ct WHERE id = :id"),
            {"ct": new_ct, "id": r.id},
        )

# 3. Atomically swap APP_ENCRYPTION_KEY in the secret store to NEW_KEY,
#    redeploy, then revoke APP_ENCRYPTION_KEY_OLD.
```

Run the script with **both keys** set in env, redeploy with **only the
new key**, then delete the old key from the secret store. Plan for a
short read-only window if you have a lot of users.

### Rotating the connector-credential key (P013)

Connector credentials (Plaid access tokens, Splitwise/exchange read-only
API keys) live in `connections.credentials_enc`, encrypted with the
**Fernet** key resolved by `pipeline/crypto.py`
(`SPENDTRAIL-ENCRYPTION-KEY` in Key Vault, or `SPENDTRAIL_ENCRYPTION_KEY`
in env). This is a *different* secret from `APP_ENCRYPTION_KEY` above.

If this key is suspected compromised, rotate it without downtime:

1. **Generate a new key** and keep it handy:
   ```bash
   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
   ```
2. **Set `ADMIN_TOKEN`** in App Service config (a long random string,
   separate from `CONNECTOR_SYNC_TOKEN`). The rotation endpoint 404s until
   this is set, so it can't be probed.
3. **Re-encrypt the database** by calling the admin endpoint. The new key
   goes in a *header*, never the body, so it stays out of access logs:
   ```bash
   curl -X POST https://<app>/api/admin/rotate-encryption-key \
        -H "X-Admin-Token: $ADMIN_TOKEN" \
        -H "X-New-Encryption-Key: <new-fernet-key>"
   # → {"rotated": N, "skipped": 0, "total": N}
   ```
   This decrypts every `credentials_enc` row with the *current* key and
   re-encrypts it with the new one, in a single all-or-nothing transaction
   (`crypto.rotate_credentials_key`). A wrong current key aborts with
   `409 rotation_failed` and changes nothing.
4. **Swap the secret store** — set `SPENDTRAIL-ENCRYPTION-KEY` (Key Vault)
   or `SPENDTRAIL_ENCRYPTION_KEY` (env) to the new key — and **redeploy**.

   ⚠️ Between steps 3 and 4 the running process still holds the OLD key, so
   it can no longer decrypt the just-rotated rows: connector **syncs will
   fail to read credentials** until the redeploy picks up the new key. Do
   step 4 immediately after step 3. User logins, dashboards, and uploads
   are unaffected (they don't touch `credentials_enc`).
5. **Revoke the old key** from the secret store once the new deploy is
   confirmed healthy.

Because rotation is idempotent (rows already under the new key are counted
as `skipped`), a re-run after an interrupted rotation is safe.

### If you lose the key

Mobile numbers become unreadable forever. The rest of the user record
(email, name, transactions, budgets) is unaffected. Recovery from an
older backup is the only path — the platform's automatic backups
include both the data and the encrypted columns.

---

## Future work (out of scope for T014)

These are deliberate ⚠️ items in the threat model table above.

1. **Encrypt `transactions.description`** — would require either
   (a) keeping a separate hashed lookup column for merchant grouping, or
   (b) maintaining materialized views in plaintext under a more
   restrictive grant. Big lift; revisit when there's a real adversarial
   threat model.
2. **Encrypt `users.email`** — requires a hashed lookup column to keep
   the unique constraint working for auth lookups.
3. **Adopt PostgreSQL pgcrypto extension** for future encrypted columns,
   so the encryption travels with the row even when read from a tool
   that doesn't know about Fernet (e.g. ad-hoc DBeaver query).
4. **BYOK / Customer-managed keys** at the platform level via Azure
   Key Vault or GCP KMS — required for some enterprise contracts.

---

## TL;DR for a security questionnaire

> SpendTrail's PostgreSQL database is hosted on Azure DB for PostgreSQL
> Flexible Server, which encrypts all data at rest with AES-256 using
> service-managed keys. All client→DB traffic is forced over TLS
> (`sslmode=require` enforced by the application at startup). Mobile
> numbers are additionally encrypted application-side with Fernet
> (AES-128-CBC + HMAC-SHA256). Card and account numbers are masked to
> the last 4 digits before persistence. Per-user data isolation is
> enforced at the database layer via PostgreSQL Row-Level Security
> policies bound to the authenticated user's UUID.
