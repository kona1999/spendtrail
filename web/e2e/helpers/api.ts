import type { Page } from "@playwright/test";

/** An uploaded statement entry (matches UploadEntry). */
export const UPLOAD_ENTRY = {
  id: "upload-1",
  bank: "chase",
  statement_month: "2024-10",
  transaction_count: 42,
  uploaded_at: "2024-10-15T10:00:00Z",
  use_azure: false,
};

/** A successful ingest response (matches IngestResult). */
export const INGEST_SUCCESS = {
  bank: "chase",
  statement_month: "2024-10",
  transactions_count: 42,
  gold_views: ["all_transactions", "monthly_summary"],
  duplicate: null,
};

/** An ingest response signalling a duplicate statement. */
export const INGEST_DUPLICATE = {
  bank: "chase",
  statement_month: "2024-10",
  transactions_count: 42,
  gold_views: [],
  duplicate: { id: "existing-1", bank: "chase", statement_month: "2024-10" },
};

/**
 * Registers route stubs for the Upload tab endpoints.
 *
 * Handles:
 *   GET  /api/ingest/uploads  → opts.uploads (default [])
 *   POST /api/ingest          → opts.ingestResponse (default INGEST_SUCCESS)
 *   DELETE /api/ingest/uploads/{id} → 204
 *
 * Must be called before the page navigates to the upload route.
 */
export async function mockUploadApi(
  page: Page,
  opts: {
    ingestResponse?: object;
    uploads?: object[];
  } = {},
) {
  const ingestBody = JSON.stringify(opts.ingestResponse ?? INGEST_SUCCESS);
  const uploadsBody = JSON.stringify(opts.uploads ?? []);

  await page.route("**/api/ingest**", (route) => {
    const url = route.request().url();
    const method = route.request().method();

    if (url.includes("/uploads/") && method === "DELETE") {
      return route.fulfill({ status: 204, body: "" });
    }
    if (url.includes("/uploads")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: uploadsBody,
      });
    }
    // POST /ingest
    return route.fulfill({
      status: 200,
      contentType: "application/json",
      body: ingestBody,
    });
  });
}

/**
 * Stubs every /api/* call not otherwise matched with sensible empty-state
 * responses so the Dashboard layout and all tabs don't crash.
 *
 * Register BEFORE page.goto() so the initial page-load requests are caught.
 */
export async function mockApiCatchAll(page: Page) {
  await page.route("**/api/**", (route) => {
    const url = route.request().url();

    // Gold layer views
    if (url.includes("/api/gold/")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ view: "unknown", rows: [], count: 0 }),
      });
    }
    // Uploads list — must return an array
    if (url.includes("/ingest/uploads")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: "[]",
      });
    }
    // Tax endpoints
    if (url.includes("/tax/categories")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ categories: [] }),
      });
    }
    if (url.includes("/tax/report")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ year: 2026, grand_total: 0, breakdown: [] }),
      });
    }
    if (url.includes("/tax/transactions")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ transactions: [] }),
      });
    }
    // Plan/billing
    if (url.includes("/plan") || url.includes("/billing")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ plan: "free" }),
      });
    }
    // Everything else: empty object
    return route.fulfill({
      status: 200,
      contentType: "application/json",
      body: "{}",
    });
  });
}
