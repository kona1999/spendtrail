# Deploying SpendTrail to Azure App Service for Containers

> **Decision source:** ADR 0001 (D1–D5) — Azure App Service, single image,
> manual `workflow_dispatch`, secrets in Application Settings.

This is a one-time setup. After it is done, every deploy is just:
**GitHub → Actions → deploy → Run workflow → production**.

---

## Prerequisites

- Azure CLI installed: `brew install azure-cli` then `az login`
- Your Azure subscription ID (find it at portal.azure.com → Subscriptions)
- The Postgres Flexible Server already exists (you provisioned it earlier)
- GitHub repo already has the `test.yml` CI workflow working

All `az` commands below use two shell variables — set them once at the top
of your terminal session:

```bash
RG="spendtrail-rg"           # resource group (create it below)
LOC="eastus"                  # same region as your Postgres server
APP="spendtrail-app"          # App Service name → <APP>.azurewebsites.net
ACR="spendtrailacr"           # Container Registry name (globally unique)
PLAN="spendtrail-plan"        # App Service plan name
```

---

## Step 1 — Resource group

```bash
az group create --name $RG --location $LOC
```

If your Postgres is already in a resource group, use that group name for `RG`
so everything stays co-located.

---

## Step 2 — Azure Container Registry

```bash
az acr create \
  --name $ACR \
  --resource-group $RG \
  --sku Basic \
  --admin-enabled true
```

Get the admin credentials you'll need for GitHub Secrets:

```bash
az acr credential show --name $ACR --resource-group $RG
```

Save the output:
- `loginServer` → `ACR_LOGIN_SERVER` GitHub Secret  (e.g. `spendtrailacr.azurecr.io`)
- `username`    → `ACR_USERNAME` GitHub Secret
- first password in `passwords` array → `ACR_PASSWORD` GitHub Secret

---

## Step 3 — App Service plan + Web App

```bash
# B2 gives 2 vCPU / 3.5 GB RAM — enough headroom for FastAPI + DB pool.
# Upgrade to P1v3 if you need more memory later.
az appservice plan create \
  --name $PLAN \
  --resource-group $RG \
  --is-linux \
  --sku B2

az webapp create \
  --name $APP \
  --resource-group $RG \
  --plan $PLAN \
  --deployment-container-image-name "${ACR}.azurecr.io/spendtrail:latest"
```

Point App Service at the ACR (lets it pull on deploy):

```bash
ACR_PWD=$(az acr credential show --name $ACR --query "passwords[0].value" -o tsv)

az webapp config container set \
  --name $APP \
  --resource-group $RG \
  --docker-custom-image-name "${ACR}.azurecr.io/spendtrail:latest" \
  --docker-registry-server-url "https://${ACR}.azurecr.io" \
  --docker-registry-server-user $ACR \
  --docker-registry-server-password $ACR_PWD
```

Tell App Service which port the container listens on:

```bash
az webapp config appsettings set \
  --name $APP --resource-group $RG \
  --settings WEBSITES_PORT=8000
```

---

## Step 4 — VNet integration (Postgres private access)

This routes all traffic from the App Service to your Postgres through the
Azure private network so you don't need to allowlist GitHub/App Service IPs
on the Postgres firewall.

**4a.** Create a delegation subnet inside the Postgres VNet:

```bash
# Replace <postgres-vnet> and <postgres-vnet-rg> with your Postgres VNet details.
# Find them: portal → your Postgres server → Networking → Virtual network

az network vnet subnet create \
  --resource-group <postgres-vnet-rg> \
  --vnet-name <postgres-vnet> \
  --name appservice-integration \
  --address-prefixes 10.0.2.0/24 \
  --delegations Microsoft.Web/serverFarms
```

**4b.** Enable VNet integration on the App Service:

```bash
SUBNET_ID=$(az network vnet subnet show \
  --resource-group <postgres-vnet-rg> \
  --vnet-name <postgres-vnet> \
  --name appservice-integration \
  --query id -o tsv)

az webapp vnet-integration add \
  --name $APP \
  --resource-group $RG \
  --vnet $SUBNET_ID
```

**4c.** Verify connectivity (optional but recommended):

```bash
az webapp ssh --name $APP --resource-group $RG
# inside the container:
# curl -v postgresql://<postgres-host>:5432
```

> **Shortcut if VNet setup feels complex:** temporarily add the App Service
> outbound IPs to the Postgres firewall rules. Run:
> `az webapp show --name $APP --resource-group $RG --query outboundIpAddresses`
> and add each IP in Postgres → Networking → Firewall rules. This is less
> secure than VNet integration but unblocks you for initial verification.

---

## Step 5 — Application Settings (runtime secrets)

These are the environment variables the container reads at startup.
They are **never committed to git** — they live only in the App Service config.

```bash
az webapp config appsettings set \
  --name $APP --resource-group $RG \
  --settings \
    AZURE_POSTGRES_URL="postgresql://spendtrail_app:<pass>@<host>.postgres.database.azure.com:5432/spendtrail?sslmode=require" \
    AZURE_STORAGE_CONNECTION_STRING="<your-connection-string>" \
    AZURE_CONTAINER_NAME="finance-pipeline" \
    SUPABASE_URL="https://<project-ref>.supabase.co" \
    SUPABASE_ANON_KEY="<anon-key>" \
    SUPABASE_JWT_SECRET="<jwt-secret>" \
    APP_ENCRYPTION_KEY="<fernet-key>" \
    SENTRY_DSN="" \
    SENTRY_ENVIRONMENT="production" \
    ENFORCE_HTTPS="true" \
    DB_REQUIRE_SSL="true" \
    LOG_FORMAT="json" \
    API_CORS_ORIGINS="https://${APP}.azurewebsites.net" \
    APP_URL="https://${APP}.azurewebsites.net" \
    CONNECTOR_SYNC_TOKEN="<random-hex>" \
    WALLET_API_KEY="" \
    ADMIN_TOKEN="<random-hex>" \
    RESEND_API_KEY="" \
    LOGIN_ALERT_FROM="SpendTrail <noreply@spendtrail.app>" \
    PLAID_ENV="production" \
    PLAID_CLIENT_ID="<plaid-client-id>" \
    PLAID_SECRET="<plaid-production-secret>" \
    PLAID_WEBHOOK_URL="https://${APP}.azurewebsites.net/api/plaid/webhook" \
    PLAID_REDIRECT_URI="https://${APP}.azurewebsites.net/dashboard/connections" \
    WEBSITES_PORT="8000"
```

> **Pending migrations** (external connectors + connection balances through
> `020_login_security`, incl. audit log, sync-lookback, export rate-limit, and
> login-security columns) apply automatically on the next deploy via the
> container's `python -m database.migrate` boot step. No manual action.

Where to find each value:
| Setting | Source |
|---|---|
| `AZURE_POSTGRES_URL` | Portal → Postgres → Connection strings |
| `AZURE_STORAGE_CONNECTION_STRING` | Portal → Storage account → Access keys |
| `SUPABASE_URL` / `SUPABASE_ANON_KEY` | Supabase dashboard → Project settings → API |
| `SUPABASE_JWT_SECRET` | Supabase dashboard → Project settings → API → JWT secret |
| `APP_ENCRYPTION_KEY` | Generate: `python -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `CONNECTOR_SYNC_TOKEN` | Shared secret guarding the connector sweep **and** the retention purge (ADR 0002; P012). Generate: `openssl rand -hex 32`. Must match the `CONNECTOR_SYNC_TOKEN` GitHub Secret used by `.github/workflows/connector-sync.yml` and `.github/workflows/retention.yml`. Leave unset to disable both scheduled jobs entirely (endpoints return 404). |
| `WALLET_API_KEY` | Holdings-provider key for the crypto wallet connector (ADR 0002, default provider Zerion — `WALLET_PROVIDER` overrides). Leave unset to no-op (wallets resolve to zero balances). Get one from the [Zerion API](https://zerion.io/api). |
| `DATA_RETENTION_MONTHS` | _(optional)_ Months of transaction history to keep before the monthly purge deletes it (P012). Default `24` (matches the privacy policy). Set `0` to disable purging. |
| `ADMIN_TOKEN` | Secret guarding the encryption-key rotation endpoint `POST /admin/rotate-encryption-key` (P013). **Separate** from `CONNECTOR_SYNC_TOKEN`. Generate: `openssl rand -hex 32`. Leave unset to disable the endpoint (returns 404). See `docs/ENCRYPTION_AT_REST.md` for the rotation runbook. |
| `RESEND_API_KEY` | _(optional)_ Transactional-email key for new-login alerts (P016). Leave unset to disable the email (the new-device check still runs and is logged, just sends nothing). Get one from [Resend](https://resend.com). |
| `LOGIN_ALERT_FROM` | _(optional)_ From-address for the new-login alert email (P016). Default `SpendTrail <noreply@spendtrail.app>`. Must be a verified sender on your email provider. |
| `PLAID_ENV` | Plaid environment: `sandbox` (test data; rejects real phone numbers) or `production` (real banks — requires Plaid Production access approval). Legacy alias `PLAID_HOST` is still honored. |
| `PLAID_CLIENT_ID` / `PLAID_SECRET` | Plaid Dashboard → Developers → Keys. **Secret is per-environment** — use the production secret when `PLAID_ENV=production`. |
| `PLAID_WEBHOOK_URL` | Public URL Plaid posts webhooks to (re-auth + transaction alerts, P004). Set to `https://<app>/api/plaid/webhook`. Also add this URL under Plaid Dashboard → Developers → Webhooks. |
| `PLAID_REDIRECT_URI` | _(production, OAuth banks)_ Required so major banks (Chase, BofA, Wells Fargo…) can redirect back. Set to `https://<app>/dashboard/connections` and register the **exact** same URI under Plaid Dashboard → Developers → API → Allowed redirect URIs. Unset is fine for sandbox / non-OAuth banks. |

---

## Step 6 — GitHub Secrets

Go to: **GitHub repo → Settings → Secrets and variables → Actions → New repository secret**

| Secret name | Value |
|---|---|
| `ACR_LOGIN_SERVER` | `spendtrailacr.azurecr.io` |
| `ACR_USERNAME` | From Step 2 |
| `ACR_PASSWORD` | From Step 2 |
| `VITE_SUPABASE_URL` | Your Supabase URL (same as `SUPABASE_URL`) |
| `VITE_SUPABASE_ANON_KEY` | Your Supabase anon key |
| `AZURE_CREDENTIALS` | Service principal JSON — see below |
| `AZURE_APP_SERVICE_NAME` | `spendtrail-app` |
| `AZURE_RESOURCE_GROUP` | `spendtrail-rg` |
| `APP_BASE_URL` | `https://spendtrail-app.azurewebsites.net` (no trailing slash) — used by `connector-sync.yml` + `retention.yml` |
| `CONNECTOR_SYNC_TOKEN` | Same value as the `CONNECTOR_SYNC_TOKEN` App Service setting — used by `connector-sync.yml` + `retention.yml` |

**Creating the service principal** (`AZURE_CREDENTIALS`):

```bash
SUBSCRIPTION_ID=$(az account show --query id -o tsv)

az ad sp create-for-rbac \
  --name "spendtrail-deploy" \
  --role contributor \
  --scopes "/subscriptions/${SUBSCRIPTION_ID}/resourceGroups/${RG}" \
  --json-auth
```

Copy the entire JSON output and paste it as the `AZURE_CREDENTIALS` secret.

---

## Step 7 — First deploy

1. Push any pending commits to `main`.
2. Go to **GitHub → Actions → deploy → Run workflow → Branch: main → Run**.
3. Watch the logs — the workflow will:
   - Build the image (~3–4 min first time, ~90s with cache)
   - Push to ACR
   - Deploy to App Service
   - Poll `/api/health` until it returns 200
4. Open `https://spendtrail-app.azurewebsites.net` — you should see the React SPA.

---

## Supabase: add the production URL to the redirect allow-list

After the first deploy, go to:
**Supabase → Authentication → URL Configuration → Redirect URLs**

Add: `https://spendtrail-app.azurewebsites.net`

This is required for OAuth (Google) and OTP email magic-link logins to
redirect back to your prod URL instead of localhost.

---

## Rollback

Every deploy tags the image with the git SHA. To roll back:

```bash
# Find the previous good SHA in GitHub Actions → deploy → previous run
az webapp config container set \
  --name $APP --resource-group $RG \
  --docker-custom-image-name "${ACR}.azurecr.io/spendtrail:<previous-sha>"

az webapp restart --name $APP --resource-group $RG
```

---

## Custom domain + HTTPS (optional)

App Service provides HTTPS at `<app>.azurewebsites.net` for free. If you add
a custom domain:

1. Portal → App Service → Custom domains → Add custom domain
2. Add CNAME `spendtrail.yourdomain.com → spendtrail-app.azurewebsites.net`
3. Portal → App Service → TLS/SSL bindings → Managed certificate → create

Update `API_CORS_ORIGINS` and `APP_URL` in Application Settings to the new domain.
Update Supabase redirect URLs to the new domain.
