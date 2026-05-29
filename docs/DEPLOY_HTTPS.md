# HTTPS in Production

SpendTrail is designed to run behind a TLS-terminating reverse proxy.
The application itself **does not handle certificates** — TLS is delegated
to the hosting platform, which is the right separation of concerns:
certificate renewal, rotation, and revocation become operational concerns
of the platform, not of your code.

This doc covers the two supported deployment paths and the (small) set of
environment variables that switch the app from "dev / plain HTTP" mode to
"production / behind HTTPS proxy" mode.

---

## TL;DR

| Platform                  | Certificates | Action required                              |
|---------------------------|--------------|----------------------------------------------|
| Azure App Service         | Automatic    | Set the env vars below; no certbot needed.   |
| GCP Cloud Run             | Automatic    | Set the env vars below; no certbot needed.   |
| Self-managed VM (later)   | Manual       | Use Caddy (recommended) or nginx + certbot.  |

If you change platforms, the **only** thing that changes is who issues the
certificate. The app-side config is identical.

---

## Required environment variables in production

```bash
# Turn on the http→https 301 redirect inside the app.
# Safe to enable on Azure / Cloud Run because they always forward
# X-Forwarded-Proto: https from the edge.
ENFORCE_HTTPS=true

# HSTS — tell browsers to remember "use HTTPS for this domain".
# 31536000 = 1 year. Only emitted when the request scheme is https,
# so this header is invisible during local dev.
HSTS_MAX_AGE_SECONDS=31536000
HSTS_INCLUDE_SUBDOMAINS=true
HSTS_PRELOAD=false   # set true only after submitting to hstspreload.org

# The public URL of your deployment. Used by Supabase Auth as the OAuth
# redirect URL — must exactly match an entry in Supabase Dashboard →
# Authentication → URL Configuration → Redirect URLs.
APP_URL=https://spendtrail.example.com

# Lock CORS down from "*" to your real frontend origin(s).
API_CORS_ORIGINS=https://app.spendtrail.example.com
```

---

## Uvicorn startup flags

When something else (App Service, Cloud Run, nginx) terminates TLS in
front of the app, uvicorn sees plain HTTP. It must be told to trust the
proxy's `X-Forwarded-Proto: https` header so `request.url.scheme` returns
`"https"` and the security headers (HSTS, secure cookies) kick in.

```bash
uvicorn api.main:app \
    --proxy-headers \
    --forwarded-allow-ips='*' \
    --host 0.0.0.0 \
    --port "${PORT:-8000}"
```

`--forwarded-allow-ips='*'` is safe **only** when the only client that can
reach uvicorn directly is the platform proxy. That is the case for App
Service and Cloud Run, which only expose their own load balancer to the
internet. Never use this flag on a port that is directly internet-exposed.

---

## Path 1 — Azure App Service

1. **Create the Web App** (Linux, Python 3.11). Azure provides a free
   `*.azurewebsites.net` certificate immediately; no setup needed.
2. **Custom domain + managed certificate** (recommended):
   - *Custom domains* → add `spendtrail.example.com` and prove ownership
     via the TXT record Azure shows you.
   - *TLS/SSL settings* → *Private Key Certificates (.pfx)* → *Create
     App Service Managed Certificate* → bind it to your hostname. Azure
     renews automatically every 6 months.
3. **HTTPS Only**: in the Web App's *TLS/SSL settings* tab, flip
   *HTTPS Only* to **On**. Azure will 301-redirect any plain HTTP request
   before it reaches the app — `ENFORCE_HTTPS=true` becomes a belt-and-
   suspenders safety net.
4. **Startup command**: in *Configuration → General settings → Startup
   Command*, set the uvicorn line above.
5. **Application settings** (env vars): paste the production env vars
   listed earlier.

## Path 2 — GCP Cloud Run

1. **Deploy the container**: `gcloud run deploy spendtrail --source .`
   Cloud Run gives you `https://spendtrail-xxx-uc.a.run.app` for free
   with a Google-managed cert immediately.
2. **Custom domain**: *Cloud Run → Manage Custom Domains → Add Mapping*.
   Cloud Run provisions and renews the certificate automatically.
3. **HTTPS only**: Cloud Run only ever serves HTTPS — there is no HTTP
   listener to disable. `ENFORCE_HTTPS=true` is still a useful defense
   for direct-IP traffic that never reaches the cert path.
4. **Env vars**: pass via the `--set-env-vars` flag or the console.
5. **Port**: Cloud Run sets `$PORT`; the uvicorn line above already
   uses `${PORT:-8000}`.

## Path 3 (later) — Self-managed VM with Caddy

When/if you move off App Service / Cloud Run, Caddy is the simplest
Let's Encrypt setup that exists. A two-line `Caddyfile`:

```
spendtrail.example.com {
    reverse_proxy localhost:8000
}
```

That's it. Caddy obtains the certificate via the HTTP-01 challenge on
first boot, renews it 30 days before expiry, and forwards
`X-Forwarded-Proto: https` to uvicorn automatically.

---

## Supabase Auth: update redirect URLs

Whichever platform you choose, **Supabase Auth** must know about your
production URL or every OAuth/OTP login will fail:

1. Supabase Dashboard → *Authentication* → *URL Configuration*
2. Add your production URL to *Site URL* and to the *Redirect URLs* list.
3. Keep `http://localhost:8501` (Streamlit) and `http://localhost:8000`
   (API) in the Redirect URLs list for local dev.

---

## Verification checklist

After deploy:

- [ ] `curl -I https://spendtrail.example.com/health` returns `HTTP/2 200`
- [ ] `curl -I http://spendtrail.example.com/health` returns `301 → https://...`
- [ ] `curl -sI https://spendtrail.example.com/health | grep -i strict-transport-security`
      shows `Strict-Transport-Security: max-age=31536000; includeSubDomains`
- [ ] Browser DevTools → Security tab → certificate is valid and trusted
- [ ] Supabase login from production URL succeeds (OAuth redirect lands back on HTTPS)
