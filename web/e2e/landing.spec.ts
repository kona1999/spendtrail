import { test, expect } from "@playwright/test";

test.describe("Landing page", () => {
  test.beforeEach(async ({ page }) => {
    await page.goto("/");
  });

  test("renders hero headline and CTA buttons", async ({ page }) => {
    await expect(page).toHaveTitle(/SpendTrail/i);
    // Hero headline contains brand name
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    // Primary CTA
    await expect(
      page.getByRole("link", { name: /get started/i }).first(),
    ).toBeVisible();
    // Sign-in link
    await expect(
      page.getByRole("link", { name: /sign in/i }).first(),
    ).toBeVisible();
  });

  test("shows supported bank logos / bank list", async ({ page }) => {
    // The landing page lists supported banks in the features / hero section
    const body = await page.textContent("body");
    expect(body).toMatch(/chase|amex|bank of america/i);
  });

  test("pricing section renders Free and Pro tiers", async ({ page }) => {
    await page.getByText(/pricing/i).first().scrollIntoViewIfNeeded();
    await expect(page.getByText(/free/i).first()).toBeVisible();
    await expect(page.getByText(/pro/i).first()).toBeVisible();
  });

  test("Get Started link navigates to /login", async ({ page }) => {
    await page.getByRole("link", { name: /get started/i }).first().click();
    await expect(page).toHaveURL(/\/login/);
  });

  test("Sign In link navigates to /login", async ({ page }) => {
    await page.getByRole("link", { name: /sign in/i }).first().click();
    await expect(page).toHaveURL(/\/login/);
  });
});
