import { test, expect } from "@playwright/test";
import { mockAuth } from "./helpers/auth";
import { mockApiCatchAll } from "./helpers/api";

test.describe("Auth", () => {
  test("login page renders email and password fields", async ({ page }) => {
    await page.goto("/login");
    await expect(page.locator('input[type="email"]')).toBeVisible();
    await expect(page.locator('input[type="password"]')).toBeVisible();
    await expect(page.getByRole("button", { name: /sign in/i })).toBeVisible();
  });

  test("unauthenticated request to /dashboard redirects to /login", async ({
    page,
  }) => {
    await page.goto("/dashboard");
    await expect(page).toHaveURL(/\/login/);
  });

  test("authenticated user is not redirected away from /dashboard", async ({
    page,
  }) => {
    await mockAuth(page);
    await mockApiCatchAll(page);
    await page.goto("/dashboard");
    await expect(page).toHaveURL(/\/dashboard/);
  });

  test("authenticated user visiting / is redirected to /dashboard", async ({
    page,
  }) => {
    await mockAuth(page);
    await mockApiCatchAll(page);
    await page.goto("/");
    await expect(page).toHaveURL(/\/dashboard/);
  });
});
