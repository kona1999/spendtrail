import { createClient } from "@supabase/supabase-js";
import { DEMO } from "../demo/mode";

// The static demo has no auth backend; a placeholder client keeps imports
// working (it is never called — AuthContext fakes the session in demo mode).
const url = DEMO ? "https://demo.invalid" : (import.meta.env.VITE_SUPABASE_URL as string);
const anonKey = DEMO ? "demo" : (import.meta.env.VITE_SUPABASE_ANON_KEY as string);

if (!url || !anonKey) {
  // Surface a clear error in the console rather than failing silently.
  console.error(
    "Missing VITE_SUPABASE_URL or VITE_SUPABASE_ANON_KEY. Copy .env.example to .env.",
  );
}

export const supabase = createClient(url ?? "", anonKey ?? "", {
  auth: {
    persistSession: !DEMO,
    autoRefreshToken: !DEMO,
    detectSessionInUrl: !DEMO,
  },
});
