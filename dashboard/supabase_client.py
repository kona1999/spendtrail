"""
SpendTrail — Supabase client singleton.

Requires two env vars in .env:
    SUPABASE_URL      — https://<project-ref>.supabase.co
    SUPABASE_ANON_KEY — public anon key (safe to expose in client code)

The anon key is used for all user-context operations (sign_up, sign_in,
get_user validation). No service-role key is needed because JWT validation
is performed via the Supabase API with the bearer token directly.
"""

import os
from dotenv import load_dotenv
from supabase import create_client, Client

load_dotenv()

_client: Client | None = None
_admin_client: Client | None = None


def get_supabase() -> Client:
    """Return the singleton Supabase client (lazy init)."""
    global _client
    if _client is None:
        url = os.environ.get("SUPABASE_URL", "")
        key = os.environ.get("SUPABASE_ANON_KEY", "")
        if not url or not key:
            raise RuntimeError(
                "SUPABASE_URL and SUPABASE_ANON_KEY must be set in your .env file.\n"
                "Create a free project at https://supabase.com and copy the keys "
                "from Project Settings → API."
            )
        _client = create_client(url, key)
    return _client


def get_supabase_admin() -> Client:
    """
    Return a Supabase client backed by the SERVICE ROLE key, for privileged
    admin operations (e.g. auth.admin.delete_user during GDPR erasure).

    NEVER expose this client or its key to the browser — it bypasses RLS.
    Requires SUPABASE_SERVICE_ROLE_KEY (Project Settings → API → service_role).
    """
    global _admin_client
    if _admin_client is None:
        url = os.environ.get("SUPABASE_URL", "")
        key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")
        if not url or not key:
            raise RuntimeError(
                "SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY must be set to perform "
                "admin operations. Copy the service_role key from Supabase "
                "Project Settings → API (keep it secret — server-side only)."
            )
        _admin_client = create_client(url, key)
    return _admin_client
