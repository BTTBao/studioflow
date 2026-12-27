import { expect, test, type Page } from "@playwright/test";

const API_BASE = `http://127.0.0.1:${process.env.E2E_API_PORT ?? "8100"}`;
const E2E_PASSWORD = process.env.E2E_TEST_PASSWORD ?? "E2eTestPass#2026!";

async function signInViaUi(page: Page, email: string, password = E2E_PASSWORD) {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Studio Staff Sign In" })).toBeVisible();
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page.getByTestId("session-role-badge")).toBeVisible();
}

async function signOutViaUi(page: Page) {
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("heading", { name: "Studio Staff Sign In" })).toBeVisible();
}

test.describe("StudioFlow DressRent E2E Suite", () => {
  test("1. Staff login, authenticated session persistence, and logout cleanup", async ({
    page,
    request,
  }) => {
    await signInViaUi(page, "staff-a@e2e.studioflow.vn");
    await expect(page.getByTestId("session-role-badge")).toHaveText("STAFF");
    await expect(page.getByTestId("studio-brand-name")).toHaveText("Studio Alpha DressRent");

    // Capture stored refresh token before reload/logout to verify revocation on sign-out
    const sessionBeforeReload = await page.evaluate(() =>
      window.sessionStorage.getItem("sf_session_v1"),
    );
    expect(sessionBeforeReload).not.toBeNull();
    const parsedSession = JSON.parse(sessionBeforeReload!) as { refreshToken: string };

    // Reload keeps authenticated staff session alive
    await page.reload();
    await expect(page.getByTestId("session-role-badge")).toHaveText("STAFF");

    // Scenario 10: Logout clears sessionStorage, resets branding, and revokes refresh token
    await signOutViaUi(page);
    const sessionAfterLogout = await page.evaluate(() =>
      window.sessionStorage.getItem("sf_session_v1"),
    );
    expect(sessionAfterLogout).toBeNull();

    const refreshAttempt = await request.post(`${API_BASE}/api/v1/auth/refresh`, {
      data: { refreshToken: parsedSession.refreshToken },
    });
    expect(refreshAttempt.status()).toBe(401);
  });

  test("2. Customer, catalog, and physical asset CRUD smoke", async ({ page }) => {
    await signInViaUi(page, "owner-a@e2e.studioflow.vn");
    await expect(page.getByTestId("session-role-badge")).toHaveText("OWNER");

    // Seeded catalog product is visible
    await expect(page.getByText("Royal Lace Bridal Gown")).toBeVisible();
    await expect(page.getByText("E2E-GOWN-01", { exact: true })).toBeVisible();

    // Create a new physical asset
    await page.getByPlaceholder("Asset code (e.g. GOWN-001)").fill("E2E-NEW-ASSET-01");
    await page.getByPlaceholder("Size (S/M/L)").fill("L");
    await page.getByRole("button", { name: "Add Physical Asset" }).click();
    await expect(page.locator("code", { hasText: "E2E-NEW-ASSET-01" })).toBeVisible();

    // Create a new customer
    await page.getByPlaceholder("Full name").fill("Tran Gia Bao");
    await page.getByPlaceholder("Phone").fill("0909888777");
    await page.getByRole("button", { name: "Add Customer" }).click();
    await expect(page.getByText("Tran Gia Bao")).toBeVisible();
  });

  test("3-5. Draft rental order creation, add/remove items, and confirmation policy gate", async ({
    page,
  }) => {
    // Staff creates a draft order and adds/removes rental items
    await signInViaUi(page, "staff-a@e2e.studioflow.vn");
    await page.getByRole("button", { name: "Draft Orders" }).click();
    await expect(page.getByRole("heading", { name: /Draft Rental Orders/ })).toBeVisible();

    // Select seeded customer & create draft order
    const customerSelect = page.locator("form select").first();
    await customerSelect.selectOption({ index: 1 });
    await page.getByPlaceholder("Order code (e.g. ORD-001)").fill("ORD-E2E-001");
    await page.getByRole("button", { name: "Create Draft" }).click();

    await expect(page.locator("code", { hasText: "ORD-E2E-001" }).first()).toBeVisible();
    await expect(page.getByText("(v1)")).toBeVisible();

    // Add item with optional price snapshot -> increments version to v2
    const assetSelect = page.locator("form select").nth(1);
    await assetSelect.selectOption({ index: 1 });
    await page.getByPlaceholder("Optional price snapshot (VND)").fill("1500000");
    await page.getByRole("button", { name: "Add Item" }).click();
    await expect(page.getByText("(v2)")).toBeVisible();
    await expect(page.getByText("1500000.00 VND")).toBeVisible();

    // Remove item -> increments version to v3
    await page.getByRole("button", { name: "Remove" }).first().click();
    await expect(page.getByText("(v3)")).toBeVisible();
    await expect(page.getByText("No items on this draft order.")).toBeVisible();

    // Re-add one item so Owner can test the confirmation policy gate on a populated draft
    await assetSelect.selectOption({ index: 1 });
    await page.getByRole("button", { name: "Add Item" }).click();
    await expect(page.getByText("(v4)")).toBeVisible();

    await signOutViaUi(page);

    // Owner attempts to confirm draft -> blocked by RENTAL_CONFIRMATION_POLICY_APPROVED=false
    await signInViaUi(page, "owner-a@e2e.studioflow.vn");
    await page.getByRole("button", { name: "Draft Orders" }).click();
    await page.locator("tr", { hasText: "ORD-E2E-001" }).click();

    const confirmResponsePromise = page.waitForResponse(
      (res) => res.url().includes("/confirm") && res.request().method() === "POST",
    );
    await page.getByTestId("confirm-order-btn").click();
    const confirmResponse = await confirmResponsePromise;
    expect(confirmResponse.status()).toBe(409);

    const confirmBody = (await confirmResponse.json()) as { error?: { code?: string } };
    expect(confirmBody.error?.code).toBe("CONFIRMATION_POLICY_NOT_APPROVED");
    await expect(page.locator(".sf-alert")).toContainText("confirmation");
  });

  test("6. Staff & Cashier restricted UI and backend HTTP 403 enforcement", async ({
    page,
    request,
  }) => {
    // Cashier has read-only access: no Branding Settings tab, no Add Asset / Add Customer / Create Draft forms
    await signInViaUi(page, "cashier-a@e2e.studioflow.vn");
    await expect(page.getByTestId("session-role-badge")).toHaveText("CASHIER");
    await expect(page.getByRole("button", { name: "Branding Settings" })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Add Physical Asset" })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Add Customer" })).toHaveCount(0);

    await page.getByRole("button", { name: "Draft Orders" }).click();
    await expect(page.getByRole("button", { name: "Create Draft" })).toHaveCount(0);

    // Verify backend enforces 403 directly for Cashier and Staff tokens
    for (const restrictedEmail of [
      "cashier-a@e2e.studioflow.vn",
      "staff-a@e2e.studioflow.vn",
    ]) {
      const loginRes = await request.post(`${API_BASE}/api/v1/auth/login`, {
        data: { email: restrictedEmail, password: E2E_PASSWORD },
      });
      expect(loginRes.status()).toBe(200);
      const { accessToken } = (await loginRes.json()) as { accessToken: string };
      const authHeaders = { Authorization: `Bearer ${accessToken}` };

      const brandingPatch = await request.patch(`${API_BASE}/api/v1/tenants/current/branding`, {
        headers: authHeaders,
        data: { studioName: "Unauthorized Rename" },
      });
      expect(brandingPatch.status()).toBe(403);

      const assetPost = await request.post(`${API_BASE}/api/v1/inventory/assets`, {
        headers: authHeaders,
        data: { assetCode: "UNAUTH-ASSET-1" },
      });
      expect(assetPost.status()).toBe(403);
    }
  });

  test("7 & 9. Owner branding persistence after reload, tenant isolation, and logout/tenant switch reset", async ({
    page,
  }) => {
    await signInViaUi(page, "owner-a@e2e.studioflow.vn");

    // Tenant isolation: Studio Beta's secret asset must NEVER appear in Studio Alpha
    await expect(page.getByText("E2E-BOOKED-01")).toBeVisible();
    await expect(page.getByText("BETA-SECRET-99")).toHaveCount(0);

    // Owner updates Studio Alpha branding
    await page.getByRole("button", { name: "Branding Settings" }).click();
    await expect(page.getByTestId("branding-settings-page")).toBeVisible();

    await page.getByLabel("Studio Name").fill("Alpha Couture Atelier");
    await page.getByLabel("Logo URL").fill("/assets/demo-logo.png");
    await page.getByLabel("Primary Color", { exact: true }).fill("#4c1d95");
    await page.getByLabel("Accent Color", { exact: true }).fill("#be185d");
    await page.getByLabel("Surface Color", { exact: true }).fill("#faf5ff");
    await page.getByRole("button", { name: "Save Branding" }).click();

    await expect(page.getByTestId("branding-saved-notice")).toBeVisible();
    await expect(page.getByTestId("studio-brand-name")).toHaveText("Alpha Couture Atelier");

    const primaryAfterSave = await page.evaluate(() =>
      getComputedStyle(document.documentElement).getPropertyValue("--sf-primary").trim(),
    );
    expect(primaryAfterSave).toBe("#4c1d95");

    // Reload browser page: persisted branding is re-hydrated from PostgreSQL
    await page.reload();
    await expect(page.getByTestId("studio-brand-name")).toHaveText("Alpha Couture Atelier");
    const primaryAfterReload = await page.evaluate(() =>
      getComputedStyle(document.documentElement).getPropertyValue("--sf-primary").trim(),
    );
    expect(primaryAfterReload).toBe("#4c1d95");

    // Logout MUST strip Studio Alpha's custom branding back to platform defaults
    await signOutViaUi(page);
    await expect(page.getByTestId("studio-brand-name")).toHaveText("StudioFlow DressRent");
    const primaryAfterLogout = await page.evaluate(() =>
      getComputedStyle(document.documentElement).getPropertyValue("--sf-primary").trim(),
    );
    expect(primaryAfterLogout).toBe("#1f3a5f");

    // Switch to Studio Beta Owner -> loads Studio Beta branding & isolated inventory
    await signInViaUi(page, "owner-b@e2e.studioflow.vn");
    await expect(page.getByTestId("studio-brand-name")).toHaveText("Studio Beta Exclusive");
    const betaPrimary = await page.evaluate(() =>
      getComputedStyle(document.documentElement).getPropertyValue("--sf-primary").trim(),
    );
    expect(betaPrimary).toBe("#065f46");
    await expect(page.locator("code", { hasText: "BETA-SECRET-99" })).toBeVisible();
    await expect(page.locator("code", { hasText: "E2E-BOOKED-01" })).toHaveCount(0);
  });

  test("8. Availability calendar renders booked, custody_unavailable, cleaning, and maintenance distinctly", async ({
    page,
  }) => {
    await signInViaUi(page, "staff-a@e2e.studioflow.vn");
    await page.getByRole("button", { name: "Availability Calendar" }).click();
    await expect(page.getByTestId("availability-calendar-page")).toBeVisible();

    const bookedRow = page.getByTestId("calendar-row-E2E-BOOKED-01");
    await expect(bookedRow).toBeVisible();
    await expect(bookedRow.locator('[data-state="booked"]').first()).toBeVisible();

    const custodyRow = page.getByTestId("calendar-row-E2E-CUSTODY-01");
    await expect(custodyRow).toBeVisible();
    await expect(custodyRow.locator('[data-state="custody_unavailable"]').first()).toBeVisible();
    await expect(custodyRow).toContainText("custody_unavailable_overlap");

    const cleaningRow = page.getByTestId("calendar-row-E2E-CLEANING-01");
    await expect(cleaningRow).toBeVisible();
    await expect(cleaningRow.locator('[data-state="cleaning"]').first()).toBeVisible();

    const maintRow = page.getByTestId("calendar-row-E2E-MAINT-01");
    await expect(maintRow).toBeVisible();
    await expect(maintRow.locator('[data-state="maintenance"]').first()).toBeVisible();
    await expect(maintRow.locator('[data-state="booked"]').first()).toBeVisible();
    await expect(maintRow).toContainText("maintenance_overlap");

    // Tenant B secret asset must NOT appear in Studio Alpha calendar
    await expect(page.getByTestId("calendar-row-BETA-SECRET-99")).toHaveCount(0);
  });
});
