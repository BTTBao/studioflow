import { expect, test, type Page } from "@playwright/test";

const E2E_PASSWORD = process.env.E2E_TEST_PASSWORD ?? "E2eTestPass#2026!";

async function signIn(page: Page, email: string) {
  await page.goto("/", { waitUntil: "domcontentloaded" });
  const signOut = page.getByTestId("sign-out-btn");
  if (await signOut.isVisible().catch(() => false)) {
    await signOut.click();
  }
  await expect(page.getByTestId("login-heading")).toBeVisible();
  await page.getByTestId("login-email-input").fill(email);
  await page.getByTestId("login-password-input").fill(E2E_PASSWORD);
  await page.getByTestId("login-submit-btn").click();
  await expect(page.getByTestId("session-role-badge")).toBeVisible();
}

test.describe("Today Dashboard & Design Foundation UX Verification", () => {
  test("Owner Today answers daily workflow questions, demotes analytics, and stays responsive", async ({
    page,
  }) => {
    await signIn(page, "owner-a@e2e.studioflow.vn");
    await expect(page.getByTestId("operations-dashboard-page")).toBeVisible();

    // Primary daily workflow panels visible above the fold
    await expect(page.getByTestId("dashboard-quick-actions")).toBeVisible();
    await expect(page.getByTestId("analytics-kpi-grid")).toBeVisible();
    await expect(page.getByTestId("today-shoots-panel")).toBeVisible();
    await expect(page.getByTestId("analytics-attention-panel")).toBeVisible();
    await expect(page.getByTestId("today-production-panel")).toBeVisible();

    // Advanced analytics breakdown is collapsed by default
    const disclosure = page.getByTestId("analytics-details-disclosure");
    await expect(disclosure).toBeVisible();
    await expect(disclosure).not.toHaveAttribute("open", "");

    // Keyboard accessibility: html lang="vi" and skip link is the first Tab stop after page load
    await expect(page.locator("html")).toHaveAttribute("lang", "vi");
    await page.reload({ waitUntil: "domcontentloaded" });
    await expect(page.getByTestId("operations-dashboard-page")).toBeVisible();
    await page.keyboard.press("Tab");
    const focusedClass = await page.evaluate(() => document.activeElement?.className ?? "");
    expect(focusedClass).toContain("sf-skip-link");

    // Applying analytics filter expands the breakdown cleanly
    await page.getByTestId("analytics-refresh-btn").click();
    await expect(page.getByTestId("analytics-details-disclosure")).toHaveAttribute("open", "");

    // Multi-viewport zero horizontal overflow & accessible mobile drawer focus restoration
    for (const vp of [
      { width: 1280, height: 800 },
      { width: 768, height: 1024 },
      { width: 390, height: 844 },
    ]) {
      await page.setViewportSize(vp);
      const metrics = await page.evaluate(() => ({
        scrollWidth: document.documentElement.scrollWidth,
        innerWidth: window.innerWidth,
      }));
      expect(metrics.scrollWidth).toBeLessThanOrEqual(metrics.innerWidth);
    }

    // Mobile drawer opens, closes via Escape, and returns focus to trigger button
    await page.getByTestId("mobile-menu-btn").click();
    await expect(page.getByTestId("mobile-drawer")).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.getByTestId("mobile-drawer")).toHaveCount(0);
    const activeAfterClose = await page.evaluate(() =>
      document.activeElement?.getAttribute("data-testid"),
    );
    expect(activeAfterClose).toBe("mobile-menu-btn");
  });

  test("Staff Today preserves RBAC isolation and renders My Work sections cleanly", async ({
    page,
  }) => {
    await signIn(page, "staff-a@e2e.studioflow.vn");
    await expect(page.getByTestId("my-work-home-page")).toBeVisible();
    await expect(page.getByTestId("my-work-shoots-card")).toBeVisible();
    await expect(page.getByTestId("my-work-jobs-card")).toBeVisible();
    await expect(page.getByTestId("my-work-notifications-card")).toBeVisible();

    // Staff must never see owner operations analytics or admin hub
    await expect(page.getByTestId("operations-dashboard-page")).toHaveCount(0);
    await expect(page.getByTestId("nav-hub-admin")).toHaveCount(0);

    await page.setViewportSize({ width: 390, height: 844 });
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth,
    );
    expect(overflow).toBe(false);
  });

  test("Tenant Beta branding & empty states render cleanly on Today", async ({ page }) => {
    await signIn(page, "owner-b@e2e.studioflow.vn");
    await expect(page.getByTestId("studio-brand-name")).toHaveText("Studio Beta Exclusive");
    const primary = await page.evaluate(() =>
      getComputedStyle(document.documentElement).getPropertyValue("--sf-primary").trim(),
    );
    expect(primary).toBe("#065f46");
    await expect(page.getByTestId("today-shoots-panel")).toBeVisible();
    await expect(page.getByTestId("analytics-attention-panel")).toBeVisible();
  });

  test("Today Dashboard shows actionable error banner and recovers on retry", async ({ page }) => {
    let failOnce = true;
    await page.route("**/api/v1/analytics/overview*", async (route) => {
      if (failOnce) {
        failOnce = false;
        await route.fulfill({
          status: 500,
          contentType: "application/json",
          body: JSON.stringify({ error: { code: "TEMP_ERROR", message: "Simulated overview outage" } }),
        });
        return;
      }
      await route.continue();
    });

    await signIn(page, "owner-a@e2e.studioflow.vn");
    const alert = page.locator('[role="alert"]');
    await expect(alert).toContainText("Simulated overview outage");

    await alert.getByRole("button").click();
    await expect(page.getByTestId("analytics-kpi-grid")).toBeVisible();
  });
});
