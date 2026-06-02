# SpendTrail Security Audit (T013)

- **Scope:** API auth, SQL injection, IDOR / multi-tenant isolation, input
  validation, transport & secrets.
- **Method:** manual code review + an automated penetration-test suite
  (`tests/test_security_pentest.py`) that runs in CI on every push.
- **Last reviewed:** 2026-06-02
- **Overall posture:** No high or critical findings. Defenses are layered
  (auth dependency + parameterized queries + Postgres RLS). Minor
  informational notes below.

---

## 1. Authentication & authorization

**Design.** Every data endpoint depends on `current_user_id`
(`api/deps/auth.py`), which:
1. Parses the `Authorization: Bearer <jwt>` header (rejects missing/malformed).
2. Validates the token via Supabase GoTrue `get_user()` — signature + expiry
   checked server-side. Supabase rotated to ECC P-256 signing keys, so
   validation is delegated rather than done with a shared secret.
3. Resolves the internal `users.id` and binds it for RLS.

**Tests** (`test_security_pentest.py`):
- `test_no_data_endpoint_succeeds_without_auth` — no protected endpoint ever
  returns 2xx/3xx without a token (no data leak).
- `test_get_endpoints_return_401_without_auth` — every read endpoint returns
  exactly 401 unauthenticated.
- `test_malformed_auth_headers_rejected` — empty, wrong-scheme, multi-part,
  and tokenless headers all → 401.
- `test_forged_token_rejected` / `test_token_validation_exception_rejected` —
  a token Supabase can't validate (or that raises during validation) → 401,
  never 500.

**Brute-force.** Password login (legacy path) is rate-limited with lockout
after 5 failed attempts for 15 minutes (`user_repo.record_failed_attempt`).

**Finding (informational).** For POST/PATCH endpoints, an unauthenticated
request with an invalid body may surface a `422` (body validation) before the
`401`. No data is processed or returned — the request is still rejected — but
the request schema is observable to anonymous callers. Accepted as low risk;
revisit if endpoint schemas become sensitive.

---

## 2. SQL injection

**Design.** All database access goes through SQLAlchemy `text()` with **bound
parameters** (`:name`). No user input is ever string-formatted into SQL.
Repository code was reviewed end-to-end; the only dynamic SQL is column/`SET`
clause assembly in update repos, and those keys come from a fixed allow-list of
field names, never from user values.

The one place that takes a free-form selector — the Gold view name — is
validated against a whitelist dict (`_VIEWS` in `api/routes/gold.py`) and
returns 404 for anything unknown.

**Tests:**
- `test_sqli_in_gold_view_name_is_inert` — classic payloads (`'; DROP TABLE`,
  `' OR '1'='1`, UNION, etc.) as the view name → 404, never executed.
- `test_sqli_in_path_id_is_bound_not_executed` — payloads as a resource id are
  passed as bound parameters; the repo finds nothing → 404, never a 500.
- `test_sqli_in_chat_message_is_safe` — a payload as an AI message doesn't
  break the usage-accounting queries.

**Result.** No SQL injection vector found.

---

## 3. IDOR / multi-tenant isolation

**Design — defense in depth:**
1. **No client-supplied identity.** Endpoints never accept a `user_id` from the
   path, query, or body — the identity comes only from the verified token.
2. **Per-request RLS context.** `get_conn(user_id)` issues
   `SET LOCAL app.user_id` and every user-scoped table has an RLS policy
   `USING (user_id = current_setting('app.user_id')::uuid)`. Even a logic bug
   in a query cannot return another tenant's rows.
3. **Explicit `WHERE user_id = :uid`** on repo queries as a second layer.

**Tests:**
- `test_no_endpoint_accepts_client_supplied_user_id` — scans the OpenAPI schema;
  no path/query parameter is named `user_id`/`uid`/`owner_id`.
- `test_no_request_body_accepts_user_id` — no request model exposes a settable
  user id.
- `test_resource_routes_scope_to_authenticated_user` — a representative read
  route opens its DB connection with the token-derived id.
- `test_account_deletion_scopes_to_authenticated_user` — GDPR deletion erases
  only the caller.

**Result.** No IDOR vector found. A user cannot read or mutate another user's
accounts, transactions, AI history, or anything else.

---

## 4. Input validation & error handling

- All request bodies are Pydantic models — type/shape enforced before handler
  code runs.
- File uploads restricted to `.pdf`; parsing is sandboxed in a temp file that
  is always cleaned up.
- A global exception handler (`api/errors.py`) returns a generic
  `{"error": {...}}` and never leaks stack traces to clients (details go to
  structured logs + Sentry).

---

## 5. Transport, secrets & data protection

- **TLS in transit:** `ENFORCE_HTTPS=true` (301 redirect) + HSTS in prod;
  DB connections require `sslmode=require` (`database/connection.py`).
- **At rest:** Azure disk encryption (DB + Blob); mobile numbers additionally
  Fernet-encrypted at the app layer; statement card/account numbers masked to
  last-4 at parse time.
- **Secrets:** live only in App Service Application Settings — never committed,
  never sent to the browser. The Supabase **service-role** key (used for GDPR
  auth deletion) is server-side only via `get_supabase_admin()`.
- **CORS:** locked to the app origin in prod via `API_CORS_ORIGINS`.

---

## 6. Public endpoints (reviewed, intentional)

These return only constant metadata or health and are intentionally
unauthenticated:

| Path | Returns |
|------|---------|
| `/health` | service-up string |
| `/manual/meta`, `/goals/meta` | constant category/timeframe lists |
| `/gold/views` | list of view *names* (no data) |
| `/docs`, `/redoc`, `/openapi.json` | API docs UI |

No user data is reachable through any of them.

---

## 7. Recommendations / follow-ups

- **(Low)** Consider returning 401 before 422 on protected POST/PATCH so request
  schemas aren't observable anonymously (custom dependency ordering).
- **(Low)** Add a strict CSP header for the SPA (currently relies on framework
  defaults + same-origin API).
- **(Future)** Rotate the Supabase service-role key on a schedule once a
  secrets manager (Key Vault) is adopted — see ADR 0001 D4.
- **(Future)** Add automated dependency-vulnerability scanning (e.g. `pip-audit`,
  `npm audit`) to CI.

---

## How to run

```bash
pytest tests/test_security_pentest.py -v
```

Runs automatically in CI (`.github/workflows/test.yml`) on every push.
