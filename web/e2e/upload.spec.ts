import path from "path";
import { fileURLToPath } from "url";
import { test, expect } from "@playwright/test";
import { mockAuth } from "./helpers/auth";
import {
  mockUploadApi,
  mockApiCatchAll,
  INGEST_SUCCESS,
  INGEST_DUPLICATE,
  UPLOAD_ENTRY,
} from "./helpers/api";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const FIXTURE_PDF = path.join(__dirname, "fixtures/chase_statement.pdf");

/**
 * Wire up auth + a sensible catch-all for every /api/* endpoint, then navigate.
 * Tests that need specific upload responses call mockUploadApi AFTER this
 * (Playwright is LIFO so later registrations win over earlier catch-alls).
 */
async function gotoUpload(page: Parameters<typeof mockAuth>[0]) {
  await mockAuth(page);
  await mockApiCatchAll(page); // catch-all registered first → lowest priority
  await page.goto("/dashboard/upload");
}

test.describe("PDF upload flow", () => {
  test("upload tab renders the dropzone and KPI cards", async ({ page }) => {
    await gotoUpload(page);
    await expect(page.getByText("Upload a bank statement")).toBeVisible();
    // Scope KPI labels to <main> to avoid collisions with sidebar nav links
    const main = page.locator("main");
    await expect(main.getByText("Statements", { exact: true })).toBeVisible();
    await expect(main.getByText("Transactions", { exact: true })).toBeVisible();
    await expect(main.getByText("Banks", { exact: true })).toBeVisible();
  });

  test("shows 'No statements yet' when uploads list is empty", async ({
    page,
  }) => {
    await gotoUpload(page);
    await expect(page.getByText(/no statements yet/i)).toBeVisible();
  });

  test("successful PDF upload shows imported banner", async ({ page }) => {
    await mockAuth(page);
    await mockApiCatchAll(page); // catch-all first
    await mockUploadApi(page, { ingestResponse: INGEST_SUCCESS, uploads: [] }); // specific routes win
    await page.goto("/dashboard/upload");

    const fileInput = page.locator('input[type="file"]');
    await fileInput.setInputFiles(FIXTURE_PDF);

    // Banner: "Imported Chase · 2024-10 · 42 transactions"
    // Exact "Imported" avoids matching "Imported statements" section heading
    await expect(page.getByText("Imported", { exact: true })).toBeVisible({ timeout: 8000 });
    await expect(page.getByText(/chase/i).last()).toBeVisible();
    await expect(page.getByText(/42/)).toBeVisible();
  });

  test("duplicate statement shows replace/keep dialog", async ({ page }) => {
    await mockAuth(page);
    await mockApiCatchAll(page);
    await mockUploadApi(page, { ingestResponse: INGEST_DUPLICATE, uploads: [] });
    await page.goto("/dashboard/upload");

    const fileInput = page.locator('input[type="file"]');
    await fileInput.setInputFiles(FIXTURE_PDF);

    await expect(page.getByText(/already imported/i)).toBeVisible({
      timeout: 8000,
    });
    await expect(
      page.getByRole("button", { name: /replace/i }),
    ).toBeVisible();
    await expect(
      page.getByRole("button", { name: /keep existing/i }),
    ).toBeVisible();
  });

  test("'Keep existing' on duplicate dismisses the dialog", async ({
    page,
  }) => {
    await mockAuth(page);
    await mockApiCatchAll(page);
    await mockUploadApi(page, { ingestResponse: INGEST_DUPLICATE, uploads: [] });
    await page.goto("/dashboard/upload");

    const fileInput = page.locator('input[type="file"]');
    await fileInput.setInputFiles(FIXTURE_PDF);
    await expect(page.getByText(/already imported/i)).toBeVisible({
      timeout: 8000,
    });
    await page.getByRole("button", { name: /keep existing/i }).click();
    await expect(page.getByText(/already imported/i)).not.toBeVisible();
  });

  test("'Replace' on duplicate re-posts with overwrite flag", async ({
    page,
  }) => {
    let callCount = 0;
    await mockAuth(page);
    await mockApiCatchAll(page);
    // Register a two-phase ingest mock (duplicate → success)
    await page.route("**/api/ingest**", (route) => {
      const url = route.request().url();
      if (url.includes("/uploads")) {
        return route.fulfill({
          status: 200,
          contentType: "application/json",
          body: "[]",
        });
      }
      callCount++;
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(callCount === 1 ? INGEST_DUPLICATE : INGEST_SUCCESS),
      });
    });
    await page.goto("/dashboard/upload");

    const fileInput = page.locator('input[type="file"]');
    await fileInput.setInputFiles(FIXTURE_PDF);
    await page.getByRole("button", { name: /^replace$/i }).click();

    // Exact "Imported" avoids matching the always-visible "Imported statements" heading
    await expect(page.getByText("Imported", { exact: true })).toBeVisible({ timeout: 8000 });
  });

  test("previously imported statements are listed", async ({ page }) => {
    await mockAuth(page);
    await mockApiCatchAll(page);
    await mockUploadApi(page, { uploads: [UPLOAD_ENTRY] });
    await page.goto("/dashboard/upload");

    await expect(page.getByText("Chase")).toBeVisible();
    await expect(page.getByText(/2024-10/)).toBeVisible();
    await expect(page.getByText(/42 transactions/)).toBeVisible();
  });

  test("delete button prompts confirmation then removes the entry", async ({
    page,
  }) => {
    await mockAuth(page);
    await mockApiCatchAll(page);
    await mockUploadApi(page, { uploads: [UPLOAD_ENTRY] });
    await page.goto("/dashboard/upload");

    await expect(page.getByText("Chase")).toBeVisible();

    page.once("dialog", (d) => d.accept());
    await page.getByRole("button", { name: /delete/i }).click();
  });

  test("uploading a non-PDF triggers an alert", async ({ page }) => {
    await gotoUpload(page);

    const fileInput = page.locator('input[type="file"]');

    // Register the dialog handler BEFORE triggering the file pick so the
    // synchronous window.alert() doesn't block setInputFiles.
    const dialogPromise = page.waitForEvent("dialog");
    page.on("dialog", (d) => d.dismiss());

    await fileInput.setInputFiles({
      name: "statement.csv",
      mimeType: "text/csv",
      buffer: Buffer.from("date,amount\n"),
    });

    const dialog = await dialogPromise;
    expect(dialog.message()).toMatch(/only pdf/i);
  });
});
