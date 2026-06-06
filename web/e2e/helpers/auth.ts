import type { Page } from "@playwright/test";

// Supabase project ref → localStorage key prefix
const SUPABASE_HOST = "dphzfkahiromuhvbcdji";
const STORAGE_KEY = `sb-${SUPABASE_HOST}-auth-token`;

const MOCK_USER = {
  id: "00000000-0000-0000-0000-000000000001",
  aud: "authenticated",
  role: "authenticated",
  email: "e2e@spendtrail.test",
  email_confirmed_at: "2024-01-01T00:00:00Z",
  created_at: "2024-01-01T00:00:00Z",
  updated_at: "2024-01-01T00:00:00Z",
  app_metadata: { provider: "email", providers: ["email"] },
  user_metadata: {},
};

const MOCK_SESSION = {
  access_token:
    "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9." +
    "eyJzdWIiOiIwMDAwMDAwMC0wMDAwLTAwMDAtMDAwMC0wMDAwMDAwMDAwMDEiLCJlbWFpbCI6ImUyZUBzcGVuZHRyYWlsLnRlc3QiLCJyb2xlIjoiYXV0aGVudGljYXRlZCIsImV4cCI6OTk5OTk5OTk5OX0." +
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",
  token_type: "bearer",
  expires_in: 9999999999,
  expires_at: 9999999999,
  refresh_token: "fake-refresh-token",
  user: MOCK_USER,
};

/**
 * Injects a fake Supabase session into localStorage and mocks all Supabase
 * auth API calls so RequireAuth lets the page render without real credentials.
 * Also stubs the FastAPI /api/* calls referenced in each test with sensible
 * empty-state responses so the UI doesn't error out.
 *
 * Must be called BEFORE page.goto().
 */
export async function mockAuth(page: Page) {
  // Inject session into localStorage before the React app boots
  await page.addInitScript(
    ({ key, session }) => {
      localStorage.setItem(key, JSON.stringify(session));
    },
    { key: STORAGE_KEY, session: MOCK_SESSION },
  );

  // Stub Supabase auth API so the client doesn't reject the token
  await page.route("**/auth/v1/user**", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(MOCK_USER),
    }),
  );
  await page.route("**/auth/v1/token**", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(MOCK_SESSION),
    }),
  );

  // Stub any remaining Supabase REST / realtime calls
  await page.route("**/rest/v1/**", (route) =>
    route.fulfill({ status: 200, contentType: "application/json", body: "[]" }),
  );
  await page.route("**/realtime/**", (route) => route.abort());
}

export { MOCK_USER, MOCK_SESSION };
