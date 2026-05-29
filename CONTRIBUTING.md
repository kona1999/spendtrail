# Contributing to SpendTrail

SpendTrail handles real bank-statement data, so the golden rule is:
**nothing reaches production without passing automated tests through a pull
request.** This document describes the workflow, branch rules, and the
test → production path.

---

## Branching model — GitHub Flow

We use **GitHub Flow**: a single long-lived branch (`main`) that is always
deployable, with short-lived feature branches off it.

```
main ─────●────────●────────●──   protected · always deployable · = production
           \      / \      /
   feat/upload●──●   fix/x ●──●     branch → PR → CI → review → merge
```

- **`main`** is the source of truth and maps to **production**. It is
  protected — you cannot push to it directly.
- Every change starts on a **branch off `main`**, goes through a **pull
  request**, and merges only after **CI passes**.

### Branch naming

| Prefix     | Use for                              | Example                    |
|------------|--------------------------------------|----------------------------|
| `feat/`    | New functionality                    | `feat/manual-entry`        |
| `fix/`     | Bug fixes                            | `fix/duplicate-upload`     |
| `chore/`   | Tooling, deps, config, docs          | `chore/ci-postgres`        |
| `refactor/`| Internal change, no behavior change  | `refactor/gold-aggregation`|
| `docs/`    | Documentation only                   | `docs/adr-0002`            |

Keep branches small and short-lived. One logical change per branch.

---

## The workflow, step by step

```bash
# 1. Start from an up-to-date main
git checkout main
git pull

# 2. Branch
git checkout -b feat/my-change

# 3. Commit in small, logical units (see commit style below)
git add -p
git commit

# 4. Push and open a PR
git push -u origin feat/my-change
gh pr create --fill

# 5. CI runs automatically (see below). Fix until green.
# 6. Merge via the GitHub UI / `gh pr merge` once checks pass.
# 7. Delete the branch (GitHub does this automatically on merge).
```

### Commit messages

- Imperative subject line, ≤ ~72 chars: `Add manual entry tab`.
- Body explains *why*, not just *what*, when it isn't obvious.
- Reference the task ID where relevant: `T026: pytest CI on ephemeral Postgres`.

---

## Continuous integration (the "test environment")

Every push and every PR runs [`.github/workflows/test.yml`](.github/workflows/test.yml):

- Spins up an **ephemeral Postgres** service container
- Applies migrations (`python -m database.migrate`)
- Runs the full **pytest** suite

A PR **cannot be merged into `main` until this `pytest` check is green.**
This is the automated gate that stands in for a manual "test environment"
on every change.

Run it locally before pushing:

```bash
AZURE_POSTGRES_URL="postgresql://postgres:postgres@localhost:5432/spendtrail_test" \
DB_REQUIRE_SSL=false \
pytest -q
```

(The suite currently mocks the database layer, so it also passes without a
live Postgres — but keep the env vars set so future integration tests work.)

---

## Branch protection on `main`

The intended rules (see [`docs/git-workflow.md`](docs/git-workflow.md) for the
exact API payloads):

- ❌ No direct pushes — all changes via pull request
- ✅ Required status check: **`pytest`** must pass
- ✅ Branches must be up to date with `main` before merging
- ❌ No force-pushes, no branch deletion
- Linear history (squash or rebase merges)

> ⚠️ **Enforcement status:** GitHub Free does not allow branch protection or
> rulesets on **private** repositories, so these rules are **policy-by-convention
> today, not machine-enforced.** To enforce them, either upgrade to GitHub Pro
> or make the repo public (audit history for secrets first) — then run the
> `gh api` payload in `docs/git-workflow.md`. Until then: always branch + PR +
> wait for the green `pytest` check before merging, even though nothing blocks
> a direct push.

> Solo project: human review is **not** required to merge (you can't approve
> your own PR). When the project gains a second contributor, flip on "require 1
> approving review" and CODEOWNERS review (see `docs/git-workflow.md`).

---

## Path to production

Deployment follows [ADR 0001](docs/adr/0001-deployment-and-ci.md):

```
PR  ──CI green──▶  merge to main  ──▶  deploy to STAGING  ──manual approve──▶  PRODUCTION
                                       (Azure App Service)   (GitHub Environment gate)
```

- **`staging`** and **`production`** are GitHub **Environments**.
- Promotion to `production` is a **manual `workflow_dispatch`** with an
  environment approval gate — a deliberate human action, because a regression
  that mis-categorizes a real transaction is not automatically detectable yet.
- Deploy workflows land with **T024** (Docker) and **T025** (Azure App Service).

---

## Secrets & data — never commit

- `.env`, `web/.env`, and everything under `data/` are git-ignored. Never
  force-add them.
- Production secrets live in **App Service Application Settings** and
  **GitHub Environments** — never in the repo, never in CI logs.
- Do not paste real bank data, tokens, or connection strings into issues,
  PRs, or commit messages.

---

## Before you open a PR — checklist

- [ ] Branch named with the right prefix, off the latest `main`
- [ ] `pytest -q` passes locally
- [ ] Frontend changes: `tsc --noEmit` passes (`cd web && npm run lint`)
- [ ] No secrets or `data/` files staged
- [ ] PR description explains what and why
