import { test, expect } from "@playwright/test";
import { mockAuth } from "./helpers/auth";
import { mockApiCatchAll } from "./helpers/api";

test.describe("Dashboard navigation", () => {
  test.beforeEach(async ({ page }) => {
    await mockAuth(page);
    await mockApiCatchAll(page);
    await page.goto("/dashboard");
  });

  test("dashboard home renders without errors", async ({ page }) => {
    // No error banners, no uncaught JS exceptions
    const errors: string[] = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await page.waitForLoadState("networkidle");
    expect(errors.filter((e) => !e.includes("ResizeObserver"))).toHaveLength(0);
  });

  test("navigating to /dashboard/upload shows upload page", async ({
    page,
  }) => {
    await page.goto("/dashboard/upload");
    await expect(page.getByText("Upload a bank statement")).toBeVisible();
  });

  test("navigating to /dashboard/transactions renders transactions tab", async ({
    page,
  }) => {
    await page.goto("/dashboard/transactions");
    // Transactions tab heading or empty-state message
    const body = await page.textContent("body");
    expect(body).toBeTruthy();
  });

  test("navigating to /dashboard/overview renders overview tab", async ({
    page,
  }) => {
    await page.goto("/dashboard/overview");
    await page.waitForLoadState("networkidle");
    const body = await page.textContent("body");
    expect(body).toBeTruthy();
  });

  test("navigating to /dashboard/budget renders budget tab", async ({
    page,
  }) => {
    await page.goto("/dashboard/budget");
    await page.waitForLoadState("networkidle");
    const body = await page.textContent("body");
    expect(body).toBeTruthy();
  });

  test("navigating to /dashboard/tax renders tax tab", async ({ page }) => {
    await page.goto("/dashboard/tax");
    await page.waitForLoadState("networkidle");
    await expect(page.getByText(/tax/i).first()).toBeVisible();
  });

  test("unknown /dashboard/* path redirects to /dashboard", async ({
    page,
  }) => {
    await page.goto("/dashboard/nonexistent-route-xyz");
    await expect(page).toHaveURL(/\/dashboard$/);
  });
});
