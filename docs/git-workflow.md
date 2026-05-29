# Git workflow & repository configuration

Reproducible reference for how this repo is governed. The narrative lives in
[`CONTRIBUTING.md`](../CONTRIBUTING.md); this file records the exact GitHub
configuration so it can be re-applied or audited.

- **Model:** GitHub Flow (`main` = production, short-lived feature branches)
- **Repo:** `kona1999/spendtrail` (private)
- **Review policy:** solo — gate on CI, no required human approval yet

---

## Branch protection on `main`

Applied via the GitHub API. Requires the `pytest` check (job in
`.github/workflows/test.yml`) to exist on `main` first.

```bash
gh api -X PUT repos/kona1999/spendtrail/branches/main/protection \
  --input - <<'JSON'
{
  "required_status_checks": { "strict": true, "contexts": ["pytest"] },
  "enforce_admins": true,
  "required_pull_request_reviews": { "required_approving_review_count": 0 },
  "restrictions": null,
  "required_linear_history": true,
  "allow_force_pushes": false,
  "allow_deletions": false
}
JSON
```

What each rule does:

| Rule | Effect |
|------|--------|
| `required_status_checks.contexts: ["pytest"]` | PR can't merge until the `pytest` CI job is green |
| `strict: true` | Branch must be up to date with `main` before merging |
| `required_pull_request_reviews` (count 0) | A PR is required (no direct pushes), but no human approval needed — solo |
| `enforce_admins: true` | The rules apply to admins too — nobody bypasses by pushing to `main` |
| `required_linear_history: true` | Squash/rebase merges only — no merge commits |
| `allow_force_pushes / allow_deletions: false` | `main` can't be rewritten or deleted |

> **⚠️ Enforcement status (attempted 2026-05-29):** both classic branch
> protection (`PUT .../branches/main/protection`) and the newer rulesets API
> (`POST .../rulesets`) returned **HTTP 403 — "Upgrade to GitHub Pro or make
> this repository public"**. Protection/rulesets on **private** repos require
> GitHub Pro/Team; Free supports them only on public repos. So the rules above
> are **not currently enforced.** Options:
> - **(a)** Upgrade to GitHub Pro (keeps repo private) → re-run the payload above.
> - **(b)** Make the repo public (audit git history for secrets first) → re-run.
> - **(c)** Stay as-is: enforce by convention (branch + PR + green `pytest`
>   before merge) plus the manual `workflow_dispatch` deploy gate.
>
> The CI workflow runs on every push/PR regardless of plan, so the `pytest`
> gate is always *available* — it just isn't *required* until protection can
> be enabled.

To raise the bar to a team workflow later:

```bash
# require 1 approving review + dismiss stale approvals + CODEOWNERS review
gh api -X PUT repos/kona1999/spendtrail/branches/main/protection \
  -f 'required_pull_request_reviews[required_approving_review_count]=1' \
  -F 'required_pull_request_reviews[dismiss_stale_reviews]=true' \
  -F 'required_pull_request_reviews[require_code_owner_reviews]=true' ...
```

---

## Environments (deploy gates)

Two environments back the staging → production promotion (ADR 0001 D5).
Deploy workflows themselves arrive with T024/T025.

```bash
# staging — no gate, deploys freely from main
gh api -X PUT repos/kona1999/spendtrail/environments/staging

# production — manual approval required before any deploy job runs
gh api -X PUT repos/kona1999/spendtrail/environments/production \
  --input - <<'JSON'
{
  "reviewers": [{ "type": "User", "id": 157654235 }],
  "deployment_branch_policy": { "protected_branches": true, "custom_branch_policies": false }
}
JSON
```

- `reviewers` on `production` = manual approval gate (the human "promote to
  prod" step). Same private-repo plan caveat as above applies to required
  reviewers and `deployment_branch_policy`.
- Deploy secrets (Azure publish profile, Supabase keys, etc.) are stored as
  **environment secrets**, never in the repo. Add them in
  Settings → Environments, or:
  `gh secret set AZURE_WEBAPP_PUBLISH_PROFILE --env production < profile.xml`

---

## Bootstrapping order (one-time)

Branch protection that requires `pytest` only works once `test.yml` is on
`main`. So the first-time setup order is:

1. Merge the branch that introduces `.github/workflows/test.yml` into `main`
   (protection still off) so the `pytest` check exists on `main`.
2. Apply branch protection (the `gh api` PUT above).
3. From then on, every change flows through a PR gated by `pytest`.
