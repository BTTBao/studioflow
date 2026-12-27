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

test.describe("StudioFlow DressRent E2E Suite (P3 + P4)", () => {
  test("1. Staff login, HttpOnly cookie refresh on reload (no token in storage), and logout cleanup", async ({
    page,
    context,
  }) => {
    await signInViaUi(page, "staff-a@e2e.studioflow.vn");
    await expect(page.getByTestId("session-role-badge")).toHaveText("STAFF");
    await expect(page.getByTestId("studio-brand-name")).toHaveText("Studio Alpha DressRent");

    // Verify ZERO tokens are stored in sessionStorage or localStorage
    const storageDump = await page.evaluate(() => ({
      session: Object.entries(window.sessionStorage),
      local: Object.entries(window.localStorage),
    }));
    const serializedStorage = JSON.stringify(storageDump).toLowerCase();
    expect(serializedStorage).not.toContain("refreshtoken");
    expect(serializedStorage).not.toContain("accesstoken");

    // Verify HttpOnly refresh cookie exists in browser cookie jar and is inaccessible to JS
    const cookies = await context.cookies();
    const refreshCookie = cookies.find((c) => c.name === "sf_refresh_token");
    expect(refreshCookie).toBeDefined();
    expect(refreshCookie?.httpOnly).toBe(true);
    const jsCookies = await page.evaluate(() => document.cookie);
    expect(jsCookies).not.toContain("sf_refresh_token");
    expect(jsCookies).toContain("sf_csrf_token");

    // Reload triggers HttpOnly cookie + CSRF double-submit refresh -> session stays authenticated
    await page.reload();
    await expect(page.getByTestId("session-role-badge")).toHaveText("STAFF");

    // Sessions page shows current active session
    await page.getByRole("button", { name: "Sessions" }).click();
    await expect(page.getByTestId("sessions-page")).toBeVisible();
    await expect(page.getByText("Current Session")).toBeVisible();

    // Logout clears cookies and returns to login screen
    await signOutViaUi(page);
    await page.reload();
    await expect(page.getByRole("heading", { name: "Studio Staff Sign In" })).toBeVisible();
  });

  test("2. Customer, catalog, and physical asset CRUD smoke", async ({ page }) => {
    await signInViaUi(page, "owner-a@e2e.studioflow.vn");
    await expect(page.getByTestId("session-role-badge")).toHaveText("OWNER");

    await expect(page.getByText("Royal Lace Bridal Gown")).toBeVisible();
    await expect(page.getByText("E2E-GOWN-01", { exact: true })).toBeVisible();

    await page.getByPlaceholder("Asset code (e.g. GOWN-001)").fill("E2E-NEW-ASSET-01");
    await page.getByPlaceholder("Size (S/M/L)").fill("L");
    await page.getByRole("button", { name: "Add Physical Asset" }).click();
    await expect(page.locator("code", { hasText: "E2E-NEW-ASSET-01" })).toBeVisible();

    await page.getByPlaceholder("Full name").fill("Tran Gia Bao");
    await page.getByPlaceholder("Phone").fill("0909888777");
    await page.getByRole("button", { name: "Add Customer" }).click();
    await expect(page.getByText("Tran Gia Bao")).toBeVisible();
  });

  test("3-5. Draft rental order creation, add/remove items, and confirmation policy gate", async ({
    page,
  }) => {
    await signInViaUi(page, "staff-a@e2e.studioflow.vn");
    await page.getByRole("button", { name: "Draft Orders" }).click();
    await expect(page.getByRole("heading", { name: /Draft Rental Orders/ })).toBeVisible();

    const customerSelect = page.locator("form select").first();
    await customerSelect.selectOption({ index: 1 });
    await page.getByPlaceholder("Order code (e.g. ORD-001)").fill("ORD-E2E-001");
    await page.getByRole("button", { name: "Create Draft" }).click();

    await expect(page.locator("code", { hasText: "ORD-E2E-001" }).first()).toBeVisible();
    await expect(page.getByText("(v1)")).toBeVisible();

    const assetSelect = page.locator("form select").nth(1);
    await assetSelect.selectOption({ index: 1 });
    await page.getByPlaceholder("Optional price snapshot (VND)").fill("1500000");
    await page.getByRole("button", { name: "Add Item" }).click();
    await expect(page.getByText("(v2)")).toBeVisible();
    await expect(page.getByText("1500000.00 VND")).toBeVisible();

    await page.getByRole("button", { name: "Remove" }).first().click();
    await expect(page.getByText("(v3)")).toBeVisible();
    await expect(page.getByText("No items on this draft order.")).toBeVisible();

    await assetSelect.selectOption({ index: 1 });
    await page.getByRole("button", { name: "Add Item" }).click();
    await expect(page.getByText("(v4)")).toBeVisible();

    await signOutViaUi(page);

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
    await signInViaUi(page, "cashier-a@e2e.studioflow.vn");
    await expect(page.getByTestId("session-role-badge")).toHaveText("CASHIER");
    await expect(page.getByRole("button", { name: "Branding Settings" })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Staff" })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Rental Policy" })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Add Physical Asset" })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Add Customer" })).toHaveCount(0);

    await page.getByRole("button", { name: "Draft Orders" }).click();
    await expect(page.getByRole("button", { name: "Create Draft" })).toHaveCount(0);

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

      expect(
        (
          await request.patch(`${API_BASE}/api/v1/tenants/current/branding`, {
            headers: authHeaders,
            data: { studioName: "Unauthorized Rename" },
          })
        ).status(),
      ).toBe(403);

      expect(
        (
          await request.post(`${API_BASE}/api/v1/inventory/assets`, {
            headers: authHeaders,
            data: { assetCode: "UNAUTH-ASSET-1" },
          })
        ).status(),
      ).toBe(403);

      expect(
        (
          await request.post(`${API_BASE}/api/v1/tenants/current/members`, {
            headers: authHeaders,
            data: {
              email: "blocked@e2e.studioflow.vn",
              fullName: "Blocked",
              role: "staff",
              initialPassword: "LongPassword#2026",
            },
          })
        ).status(),
      ).toBe(403);

      expect(
        (
          await request.post(`${API_BASE}/api/v1/rental-policies/drafts`, {
            headers: authHeaders,
            data: { title: "Unauthorized Policy" },
          })
        ).status(),
      ).toBe(403);
    }
  });

  test("7 & 9. Owner branding persistence after reload, tenant isolation, and logout/tenant switch reset", async ({
    page,
  }) => {
    await signInViaUi(page, "owner-a@e2e.studioflow.vn");

    await expect(page.getByText("E2E-BOOKED-01")).toBeVisible();
    await expect(page.getByText("BETA-SECRET-99")).toHaveCount(0);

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

    await page.reload();
    await expect(page.getByTestId("studio-brand-name")).toHaveText("Alpha Couture Atelier");
    const primaryAfterReload = await page.evaluate(() =>
      getComputedStyle(document.documentElement).getPropertyValue("--sf-primary").trim(),
    );
    expect(primaryAfterReload).toBe("#4c1d95");

    await signOutViaUi(page);
    await expect(page.getByTestId("studio-brand-name")).toHaveText("StudioFlow DressRent");
    const primaryAfterLogout = await page.evaluate(() =>
      getComputedStyle(document.documentElement).getPropertyValue("--sf-primary").trim(),
    );
    expect(primaryAfterLogout).toBe("#1f3a5f");

    await signInViaUi(page, "owner-b@e2e.studioflow.vn");
    await expect(page.getByTestId("studio-brand-name")).toHaveText("Studio Beta Exclusive");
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

    await expect(page.getByTestId("calendar-row-BETA-SECRET-99")).toHaveCount(0);
  });

  test("10. Owner staff management: add staff, change role, disable/reactivate, and audit trail", async ({
    page,
  }) => {
    page.on("dialog", (dialog) => void dialog.accept());

    await signInViaUi(page, "owner-a@e2e.studioflow.vn");
    await page.getByRole("button", { name: "Staff" }).click();
    await expect(page.getByTestId("staff-management-page")).toBeVisible();

    // Add a new staff member
    await page.getByLabel("New staff email").fill("stylist-a@e2e.studioflow.vn");
    await page.getByLabel("New staff full name").fill("Le Thu Ha");
    await page.getByLabel("New staff role").selectOption("cashier");
    await page.getByLabel("New staff initial password").fill("StylistPass#2026!");
    await page.getByRole("button", { name: "Add Staff Member" }).click();

    const staffRow = page.getByTestId("staff-row-stylist-a@e2e.studioflow.vn");
    await expect(staffRow).toBeVisible();

    // Change role from cashier -> manager
    await page.getByLabel("Role for stylist-a@e2e.studioflow.vn").selectOption("manager");
    await staffRow.getByRole("button", { name: "Save Role" }).click();
    await expect(page.getByTestId("staff-notice")).toContainText("manager");

    // Disable then reactivate membership
    await staffRow.getByRole("button", { name: "Disable" }).click();
    await expect(staffRow).toContainText("disabled");
    await staffRow.getByRole("button", { name: "Reactivate" }).click();
    await expect(staffRow).toContainText("active");

    // Audit trail displays recorded actions
    await expect(page.getByText("member_provisioned")).toBeVisible();
    await expect(page.getByText("role_updated")).toBeVisible();
    await expect(page.getByText("membership_disabled")).toBeVisible();
    await expect(page.getByText("membership_reactivated")).toBeVisible();
  });

  test("11. Owner creates and publishes rental policy, previews exact VND quote, and verifies tenant policy isolation", async ({
    page,
  }) => {
    await signInViaUi(page, "owner-a@e2e.studioflow.vn");
    await page.getByRole("button", { name: "Rental Policy" }).click();
    await expect(page.getByTestId("rental-policy-page")).toBeVisible();

    // Create draft v1
    await page.getByLabel("Policy Version Title").fill("Alpha 2027 Bridal Policy");
    await page.getByLabel("Reservation Deposit Mode").selectOption("percentage");
    await page.getByLabel("Reservation Deposit Percent").fill("30.00");
    await page.getByLabel("Security Deposit Mode").selectOption("fixed");
    await page.getByLabel("Security Deposit Fixed VND").fill("500000");
    await page.getByRole("button", { name: "Save Draft Policy" }).click();

    await expect(page.getByTestId("policy-version-v1")).toBeVisible();
    await expect(page.getByTestId("policy-version-v1")).toContainText("draft");

    // Publish v1
    await page.getByTestId("publish-policy-v1").click();
    await expect(page.getByTestId("current-published-policy")).toContainText(
      "Alpha 2027 Bridal Policy",
    );

    // Preview non-financial quote (49h -> 3 billable days @ 1,000,000 VND = 3,000,000 VND)
    await page.getByRole("button", { name: "Preview Quote" }).click();
    const previewBox = page.getByTestId("quote-preview-result");
    await expect(previewBox).toBeVisible();
    await expect(page.getByTestId("quote-rental-charge")).toHaveText("3,000,000 VND");
    await expect(page.getByTestId("quote-res-deposit")).toHaveText("900,000 VND");
    await expect(page.getByTestId("quote-prepayment")).toHaveText("2,100,000 VND");
    await expect(page.getByTestId("quote-sec-deposit")).toHaveText("500,000 VND");
    await expect(previewBox).toContainText("Financial movement created: NO");

    // Tenant isolation: Studio Beta Owner MUST NOT see Studio Alpha's published policy
    await signOutViaUi(page);
    await signInViaUi(page, "owner-b@e2e.studioflow.vn");
    await page.getByRole("button", { name: "Rental Policy" }).click();
    await expect(page.getByText("None published yet")).toBeVisible();
    await expect(page.getByText("Alpha 2027 Bridal Policy")).toHaveCount(0);
  });

  test("12. Controlled sandbox rental lifecycle: quote, terms acceptance, prod gate 409, sandbox confirm, whole handover, partial & final returns", async ({
    page,
  }) => {
    await signInViaUi(page, "owner-a@e2e.studioflow.vn");
    await page.getByRole("button", { name: "Draft Orders" }).click();
    await expect(page.getByRole("heading", { name: /Draft Rental Orders/ })).toBeVisible();

    // Create 2-asset draft order using dedicated synthetic sandbox gowns
    const customerSelect = page.locator("form select").first();
    await customerSelect.selectOption({ index: 1 });
    await page.getByPlaceholder("Order code (e.g. ORD-001)").fill("ORD-SBX-E2E-1");
    await page.getByRole("button", { name: "Create Draft" }).click();
    await expect(page.locator("code", { hasText: "ORD-SBX-E2E-1" }).first()).toBeVisible();

    const assetSelect = page.locator("form select").nth(1);
    await assetSelect.selectOption({ label: "E2E-SBX-GOWN-1 (available)" });
    await page.getByPlaceholder("Optional price snapshot (VND)").fill("1000000");
    await page.getByRole("button", { name: "Add Item" }).click();
    await expect(page.getByText("(v2)")).toBeVisible();

    await assetSelect.selectOption({ label: "E2E-SBX-GOWN-2 (available)" });
    await page.getByPlaceholder("Optional price snapshot (VND)").fill("1000000");
    await page.getByRole("button", { name: "Add Item" }).click();
    await expect(page.getByText("(v3)")).toBeVisible();

    // Generate immutable quote & record customer terms acceptance
    await page.getByTestId("generate-quote-btn").click();
    await expect(page.getByTestId("active-quote-panel")).toBeVisible();
    await page.getByLabel("Accepted by customer name").fill("Nguyen Minh Anh");
    await page.getByLabel("Acceptance method").selectOption("in_studio_signature");
    await page.getByLabel("Acceptance evidence reference").fill("SIGNED-SBX-2027");
    await page.getByTestId("accept-quote-btn").click();
    await expect(page.getByTestId("accepted-quote-banner")).toBeVisible();

    // Production confirmation gate MUST remain strictly closed (409)
    const prodConfirmPromise = page.waitForResponse(
      (res) => res.url().endsWith("/confirm") && res.request().method() === "POST",
    );
    await page.getByTestId("confirm-order-btn").click();
    expect((await prodConfirmPromise).status()).toBe(409);

    // Controlled sandbox confirmation (test-only gate) atomically reserves both assets
    await page.getByTestId("confirm-sandbox-btn").click();
    await expect(page.getByTestId("order-operational-status")).toHaveText("confirmed");

    // Whole-order handover checks out both assets atomically
    await page.getByTestId("whole-order-handover-btn").click();
    await expect(page.getByTestId("order-operational-status")).toHaveText("checked_out");

    // Partial return: return E2E-SBX-GOWN-1 first -> order becomes 'partially_returned'
    await page.getByTestId("return-checkbox-E2E-SBX-GOWN-1").check();
    await page.getByLabel("Return inspection condition").selectOption("good");
    await page.getByLabel("Return inspection notes").fill("Gown 1 returned in good condition");
    await page.getByTestId("record-return-btn").click();
    await expect(page.getByTestId("order-operational-status")).toHaveText("partially_returned");
    await expect(page.getByTestId("order-financial-status")).toHaveText("pending_settlement");

    // Return remaining E2E-SBX-GOWN-2 -> operational 'returned', financial stays 'pending_settlement'
    await page.getByTestId("return-checkbox-E2E-SBX-GOWN-2").check();
    await page.getByLabel("Return inspection notes").fill("Gown 2 returned clean");
    await page.getByTestId("record-return-btn").click();
    await expect(page.getByTestId("order-operational-status")).toHaveText("returned");
    await expect(page.getByTestId("order-financial-status")).toHaveText("pending_settlement");
  });

  test("13. Controlled manual financial settlement: receipts, idempotency, refund SoD approval, settlement, RBAC, and tenant isolation", async ({
    page,
  }) => {
    const parseVnd = (text: string | null): number =>
      Number((text ?? "0").replace(/[^0-9]/g, ""));

    // 1. Cashier records manual receipts, tests duplicate idempotency, and submits refund request
    await signInViaUi(page, "cashier-a@e2e.studioflow.vn");
    await page.getByRole("button", { name: "Finance & Settlement" }).click();
    await expect(page.getByTestId("finance-settlement-page")).toBeVisible();
    await expect(page.getByTestId("finance-unverified-disclaimer")).toContainText(
      "manually_recorded_unverified",
    );

    const orderSelect = page.getByTestId("finance-order-select");
    const alphaOrderOption = orderSelect.locator("option", { hasText: "ORD-SBX-E2E-1" });
    const alphaOrderId = await alphaOrderOption.getAttribute("value");
    expect(alphaOrderId).toBeTruthy();
    await orderSelect.selectOption(alphaOrderId!);

    await expect(page.getByTestId("finance-operational-status")).toContainText("returned");
    await expect(page.getByTestId("finance-settlement-status")).toContainText(
      "pending_settlement",
    );

    // RBAC: Cashier MUST NOT see Finalize Settlement or Reverse Entry controls
    await expect(page.getByTestId("finalize-settlement-btn")).toHaveCount(0);
    await expect(page.getByTestId("reverse-entry-btn")).toHaveCount(0);

    // Read quoted obligations from the summary panel
    const summaryText = await page.getByTestId("finance-summary-panel").textContent();
    const resDepMatch = summaryText?.match(/Quoted Due:\s*([\d,]+)\s*VND/);
    const secDepMatch = summaryText?.match(/Quoted Security Deposit:\s*([\d,]+)\s*VND/);
    const resDepDue = parseVnd(resDepMatch?.[1] ?? "0");
    const secDepDue = parseVnd(secDepMatch?.[1] ?? "0");
    const rentalDue = parseVnd(await page.getByTestId("sum-rental-due").textContent());
    expect(resDepDue).toBeGreaterThan(0);
    expect(secDepDue).toBeGreaterThan(0);
    expect(rentalDue).toBeGreaterThan(resDepDue);

    // Record reservation deposit (cash) with explicit idempotency key
    await page.getByTestId("receipt-category-select").selectOption("reservation_deposit");
    await page.getByTestId("receipt-amount-input").fill(String(resDepDue));
    await page.getByTestId("receipt-method-select").selectOption("cash");
    await page.getByTestId("receipt-evidence-input").fill("CASH-E2E-RES-01");
    await page.getByTestId("receipt-idem-input").fill("e2e-rcpt-res-dep-01");
    await page.getByTestId("record-receipt-btn").click();
    await expect(page.getByTestId("sum-res-dep-received")).toHaveText(
      `${resDepDue.toLocaleString("en-US")} VND`,
    );

    // Duplicate submission with SAME idempotency key MUST NOT double-post
    await page.getByTestId("receipt-category-select").selectOption("reservation_deposit");
    await page.getByTestId("receipt-amount-input").fill(String(resDepDue));
    await page.getByTestId("receipt-method-select").selectOption("cash");
    await page.getByTestId("receipt-evidence-input").fill("CASH-E2E-RES-01");
    await page.getByTestId("receipt-idem-input").fill("e2e-rcpt-res-dep-01");
    await page.getByTestId("record-receipt-btn").click();
    await expect(page.getByTestId("sum-res-dep-received")).toHaveText(
      `${resDepDue.toLocaleString("en-US")} VND`,
    );

    // Record remaining rental prepayment (bank_transfer, manually_recorded_unverified)
    const remainingRental = rentalDue - resDepDue;
    await page.getByTestId("receipt-category-select").selectOption("rental_prepayment");
    await page.getByTestId("receipt-amount-input").fill(String(remainingRental));
    await page.getByTestId("receipt-method-select").selectOption("bank_transfer");
    await page.getByTestId("receipt-evidence-input").fill("VCB-MANUAL-PREP-01");
    await page.getByTestId("receipt-idem-input").fill("e2e-rcpt-prep-01");
    await page.getByTestId("record-receipt-btn").click();
    await expect(page.getByTestId("sum-prep-received")).toHaveText(
      `${remainingRental.toLocaleString("en-US")} VND`,
    );
    // Unapplied funds MUST NOT silently reduce outstanding rental AR before explicit allocation!
    await expect(page.getByTestId("sum-outstanding-rental")).toHaveText(
      `${rentalDue.toLocaleString("en-US")} VND`,
    );

    // Record refundable security deposit (kept separate from rental revenue)
    await page.getByTestId("receipt-category-select").selectOption("security_deposit");
    await page.getByTestId("receipt-amount-input").fill(String(secDepDue));
    await page.getByTestId("receipt-method-select").selectOption("bank_transfer");
    await page.getByTestId("receipt-evidence-input").fill("VCB-MANUAL-SEC-01");
    await page.getByTestId("receipt-idem-input").fill("e2e-rcpt-sec-01");
    await page.getByTestId("record-receipt-btn").click();
    await expect(page.getByTestId("sum-sec-dep-refundable")).toHaveText(
      `${secDepDue.toLocaleString("en-US")} VND`,
    );

    // Settlement MUST remain blocked while security deposit is unrefunded
    await expect(page.getByTestId("settlement-blockers-list")).toContainText("security deposit");

    // Cashier submits refund request for the security deposit (cannot self-approve or approve at all)
    await page.getByTestId("refund-category-select").selectOption("security_deposit");
    await page.getByTestId("refund-amount-input").fill(String(secDepDue));
    await page.getByTestId("refund-reason-input").fill("Gowns returned clean; refund security deposit");
    await page.getByTestId("refund-idem-input").fill("e2e-ref-req-01");
    await page.getByTestId("submit-refund-request-btn").click();
    await expect(page.getByTestId("refund-row-requested")).toBeVisible();
    await expect(page.getByTestId("approve-refund-btn")).toHaveCount(0);

    // 2. Staff RBAC check: Finance & Settlement tab is hidden for Staff
    await signOutViaUi(page);
    await signInViaUi(page, "staff-a@e2e.studioflow.vn");
    await expect(page.getByRole("button", { name: "Finance & Settlement" })).toHaveCount(0);

    // 3. Owner (distinct approver) approves refund, records disbursement, and finalizes settlement
    await signOutViaUi(page);
    await signInViaUi(page, "owner-a@e2e.studioflow.vn");
    await page.getByRole("button", { name: "Finance & Settlement" }).click();
    await page.getByTestId("finance-order-select").selectOption(alphaOrderId!);

    await expect(page.getByTestId("refund-row-requested")).toBeVisible();
    await page.getByTestId("approve-refund-btn").click();
    await expect(page.getByTestId("refund-row-approved")).toBeVisible();

    await page.getByTestId("record-refund-btn").click();
    await expect(page.getByTestId("refund-row-recorded_as_refunded")).toBeVisible();
    await expect(page.getByTestId("sum-sec-dep-refundable")).toHaveText("0 VND");

    // Owner explicitly allocates reservation deposit & applies rental prepayment against AR
    await page.getByTestId("alloc-source-select").selectOption("reservation_deposit");
    await page.getByTestId("alloc-amount-input").fill(String(resDepDue));
    await page.getByTestId("alloc-reason-input").fill("Apply reservation deposit to rental AR");
    await page.getByTestId("post-allocation-btn").click();
    await expect(page.getByTestId("sum-res-dep-allocated")).toHaveText(
      `${resDepDue.toLocaleString("en-US")} VND`,
    );

    await page.getByTestId("alloc-source-select").selectOption("rental_prepayment");
    await page.getByTestId("alloc-amount-input").fill(String(remainingRental));
    await page.getByTestId("alloc-reason-input").fill("Apply rental prepayment to rental AR");
    await page.getByTestId("post-allocation-btn").click();
    await expect(page.getByTestId("sum-outstanding-rental")).toHaveText("0 VND");
    await expect(page.getByTestId("settlement-ready-msg")).toBeVisible();

    await page.getByTestId("finalize-settlement-btn").click();
    await expect(page.getByTestId("finance-settlement-status")).toContainText("settled");
    await expect(page.getByTestId("finance-movements-section")).toContainText(
      "apply_rental_prepayment",
    );
    await expect(page.getByTestId("finance-movements-section")).toContainText(
      "manually_recorded_unverified",
    );

    // 4. Tenant isolation: Studio Beta Owner MUST NOT see Alpha's order or financial summary
    await signOutViaUi(page);
    await signInViaUi(page, "owner-b@e2e.studioflow.vn");
    await page.getByRole("button", { name: "Finance & Settlement" }).click();
    await expect(
      page.getByTestId("finance-order-select").locator("option", { hasText: "ORD-SBX-E2E-1" }),
    ).toHaveCount(0);

    const betaLoginRes = await page.request.post(`${API_BASE}/api/v1/auth/login`, {
      data: { email: "owner-b@e2e.studioflow.vn", password: E2E_PASSWORD },
    });
    const betaToken = (await betaLoginRes.json()).accessToken as string;
    const crossTenantSummaryRes = await page.request.get(
      `${API_BASE}/api/v1/finance/orders/${alphaOrderId}/summary`,
      { headers: { Authorization: `Bearer ${betaToken}` } },
    );
    expect(crossTenantSummaryRes.status()).toBe(404);
  });

  test("14. Photo Delivery Lite & Branded Customer Portal: upload, RBAC publish guard, customer view/download, private photo block, cross-tenant block, and link revocation", async ({
    page,
    browser,
  }) => {
    // Minimal valid 1x1 synthetic PNG bytes (no real customer photos)
    const SYNTHETIC_PNG = Buffer.from(
      "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==",
      "base64",
    );

    // 1. Owner creates a draft album and uploads 1 customer-visible photo + 1 private photo
    await signInViaUi(page, "owner-a@e2e.studioflow.vn");
    await page.getByRole("button", { name: "Photo Delivery" }).click();
    await expect(page.getByTestId("photo-delivery-page")).toBeVisible();

    await page.getByTestId("album-title-input").fill("Bridal Delivery E2E 2027");
    await page.getByTestId("create-album-btn").click();
    await expect(page.getByTestId("album-detail-panel")).toContainText("Bridal Delivery E2E 2027");
    await expect(page.getByTestId("album-status-badge")).toHaveText("draft");

    // Upload 3 public customer-visible photos (to verify favorites, ZIP export & max-files=2 limit)
    for (const filename of ["bridal_public.png", "bridal_second.png", "bridal_third.png"]) {
      await page.getByTestId("photo-file-input").setInputFiles({
        name: filename,
        mimeType: "image/png",
        buffer: SYNTHETIC_PNG,
      });
      await page.getByTestId("upload-photo-btn").click();
      await expect(page.getByTestId(`asset-row-${filename}`)).toBeVisible();
    }

    // Upload private / internal photo (unchecked customer visible)
    await page.getByTestId("photo-visible-checkbox").uncheck();
    await page.getByTestId("photo-file-input").setInputFiles({
      name: "internal_private.png",
      mimeType: "image/png",
      buffer: SYNTHETIC_PNG,
    });
    await page.getByTestId("upload-photo-btn").click();
    await expect(page.getByTestId("asset-row-internal_private.png")).toBeVisible();

    // Fetch album & private asset IDs via Owner API for security assertions
    const alphaLoginRes = await page.request.post(`${API_BASE}/api/v1/auth/login`, {
      data: { email: "owner-a@e2e.studioflow.vn", password: E2E_PASSWORD },
    });
    const alphaToken = (await alphaLoginRes.json()).accessToken as string;
    const albumsListRes = await page.request.get(`${API_BASE}/api/v1/photo-albums`, {
      headers: { Authorization: `Bearer ${alphaToken}` },
    });
    const alphaAlbumId = (await albumsListRes.json()).items[0].id as string;
    const albumDetailRes = await page.request.get(
      `${API_BASE}/api/v1/photo-albums/${alphaAlbumId}`,
      { headers: { Authorization: `Bearer ${alphaToken}` } },
    );
    const albumDetailJson = (await albumDetailRes.json()) as {
      assets: Array<{ id: string; displayFilename: string }>;
    };
    const privateAssetId = albumDetailJson.assets.find(
      (a) => a.displayFilename === "internal_private.png",
    )?.id;
    expect(privateAssetId).toBeTruthy();

    // 2. Staff without publish permission CANNOT publish (UI hidden + backend 403)
    await signOutViaUi(page);
    await signInViaUi(page, "staff-a@e2e.studioflow.vn");
    await page.getByRole("button", { name: "Photo Delivery" }).click();
    await expect(page.getByTestId("album-detail-panel")).toBeVisible();
    await expect(page.getByTestId("publish-album-btn")).toHaveCount(0);
    await expect(page.getByTestId("generate-link-btn")).toHaveCount(0);

    const staffLoginRes = await page.request.post(`${API_BASE}/api/v1/auth/login`, {
      data: { email: "staff-a@e2e.studioflow.vn", password: E2E_PASSWORD },
    });
    const staffToken = (await staffLoginRes.json()).accessToken as string;
    const staffPublishRes = await page.request.post(
      `${API_BASE}/api/v1/photo-albums/${alphaAlbumId}/publish`,
      { headers: { Authorization: `Bearer ${staffToken}` } },
    );
    expect(staffPublishRes.status()).toBe(403);

    // 3. Owner publishes album and explicitly generates customer delivery link
    await signOutViaUi(page);
    await signInViaUi(page, "owner-a@e2e.studioflow.vn");
    await page.getByRole("button", { name: "Photo Delivery" }).click();
    await page.getByTestId("publish-album-btn").click();
    await expect(page.getByTestId("album-status-badge")).toHaveText("published");

    await page.getByTestId("generate-link-btn").click();
    const portalLinkEl = page.getByTestId("generated-portal-link");
    await expect(portalLinkEl).toBeVisible();
    const fullPortalUrl = (await portalLinkEl.textContent())?.trim() ?? "";
    expect(fullPortalUrl).toContain(`/portal/albums/${alphaAlbumId}#grant=`);

    // Create a Studio Beta published album to verify cross-tenant portal isolation
    const betaLoginRes = await page.request.post(`${API_BASE}/api/v1/auth/login`, {
      data: { email: "owner-b@e2e.studioflow.vn", password: E2E_PASSWORD },
    });
    const betaToken = (await betaLoginRes.json()).accessToken as string;
    const betaCustRes = await page.request.get(`${API_BASE}/api/v1/customers`, {
      headers: { Authorization: `Bearer ${betaToken}` },
    });
    const betaCustId = (await betaCustRes.json()).items[0].id as string;
    const betaAlbRes = await page.request.post(`${API_BASE}/api/v1/photo-albums`, {
      headers: { Authorization: `Bearer ${betaToken}` },
      data: { customerId: betaCustId, title: "Beta Exclusive Shoot" },
    });
    const betaAlbumId = (await betaAlbRes.json()).id as string;

    // 4. Customer opens valid delivery link in an anonymous browser context (NO staff account!)
    const customerCtx = await browser.newContext();
    const customerPage = await customerCtx.newPage();
    try {
      await customerPage.goto(fullPortalUrl);
      await expect(customerPage.getByTestId("portal-album-view")).toBeVisible();

      // Raw grant token hash MUST be stripped from the address bar immediately
      expect(customerPage.url()).not.toContain("#grant=");

      // Branded studio header renders Studio Alpha's configured tenant branding
      await expect(customerPage.getByTestId("portal-brand-name")).toHaveText(
        "Alpha Couture Atelier",
      );
      await expect(customerPage.getByTestId("portal-album-title")).toHaveText(
        "Bridal Delivery E2E 2027",
      );

      // Customer sees ONLY customer-visible photo (NOT private photo)
      await expect(customerPage.getByTestId("portal-photo-bridal_public.png")).toBeVisible();
      await expect(customerPage.getByTestId("portal-photo-internal_private.png")).toHaveCount(0);

      // Direct request for private/unpublished photo MUST be denied (404)
      const privatePhotoStatus = await customerPage.evaluate(
        async ({ apiBase, albumId, assetId }) => {
          const r = await fetch(
            `${apiBase}/api/v1/portal/albums/${albumId}/assets/${assetId}/preview`,
            { credentials: "include" },
          );
          return r.status;
        },
        { apiBase: API_BASE, albumId: alphaAlbumId, assetId: privateAssetId! },
      );
      expect(privatePhotoStatus).toBe(404);

      // Full-size preview lightbox & permitted full-res download
      await customerPage.getByTestId("portal-preview-btn-bridal_public.png").click();
      await expect(customerPage.getByTestId("portal-lightbox")).toBeVisible();
      await customerPage.getByTestId("portal-lightbox-close").click();

      await customerPage.getByTestId("portal-download-btn-bridal_public.png").click();
      await expect(customerPage.getByTestId("portal-download-status")).toContainText(
        "Downloaded bridal_public.png",
      );

      // P8 Favorites: toggle favorite on bridal_public.png and verify persistence after reload
      await customerPage.getByTestId("portal-fav-btn-bridal_public.png").click();
      await expect(customerPage.getByTestId("portal-favorite-count")).toHaveText("1 favorite(s)");
      await expect(customerPage.getByTestId("portal-fav-btn-bridal_public.png")).toContainText(
        "Favorited",
      );

      await customerPage.reload();
      await expect(customerPage.getByTestId("portal-album-view")).toBeVisible();
      await expect(customerPage.getByTestId("portal-favorite-count")).toHaveText("1 favorite(s)");
      await expect(customerPage.getByTestId("portal-fav-btn-bridal_public.png")).toContainText(
        "Favorited",
      );

      // Favorites-only filter shows only the favorited photo
      await customerPage.getByTestId("portal-filter-favorites").check();
      await expect(customerPage.getByTestId("portal-photo-bridal_public.png")).toBeVisible();
      await expect(customerPage.getByTestId("portal-photo-bridal_second.png")).toHaveCount(0);
      await customerPage.getByTestId("portal-filter-favorites").uncheck();

      // Bounded ZIP download of selected favorites succeeds (1 file <= max 2)
      await customerPage.getByTestId("portal-download-favorites-zip").click();
      await expect(customerPage.getByTestId("portal-download-status")).toContainText(
        "Downloaded favorites ZIP archive",
      );

      // Oversized ZIP (Download All = 3 visible photos > PHOTO_ZIP_MAX_FILES=2) is rejected 422
      await customerPage.getByTestId("portal-download-all-zip").click();
      await expect(customerPage.getByTestId("portal-zip-error")).toContainText(
        "Select fewer photos",
      );

      // Cross-tenant album ID tampering with valid Alpha portal session MUST be denied!
      await customerPage.goto(
        `${new URL(fullPortalUrl).origin}/portal/albums/${betaAlbumId}`,
      );
      await expect(customerPage.getByTestId("portal-error-state")).toBeVisible();

      // 5. Owner revokes the customer link -> subsequent portal access & original link fail!
      await page.getByTestId("revoke-link-btn").click();
      await expect(page.getByTestId("grant-row-revoked")).toBeVisible();
      await expect(page.getByTestId("delivery-event-asset_downloaded")).toBeVisible();
      await expect(page.getByTestId("delivery-event-access_revoked")).toBeVisible();

      await customerPage.goto(fullPortalUrl);
      await expect(customerPage.getByTestId("portal-error-state")).toBeVisible();
    } finally {
      await customerCtx.close();
    }
  });

  test("12. Studio Booking & Resource Scheduling lifecycle and RBAC enforcement", async ({
    page,
  }) => {
    await signInViaUi(page, "owner-a@e2e.studioflow.vn");
    await page.getByRole("button", { name: "Studio Scheduling" }).click();
    await expect(page.getByTestId("studio-scheduling-page")).toBeVisible();

    // Owner creates Studio Room + Photographer resources
    await page.getByTestId("resource-type-select").selectOption("studio_room");
    await page.getByTestId("resource-code-input").fill("RM-E2E-1");
    await page.getByTestId("resource-name-input").fill("Daylight Studio E2E");
    await page.getByTestId("create-resource-btn").click();
    await expect(page.getByTestId("studio-availability-table")).toContainText("RM-E2E-1");

    await page.getByTestId("resource-type-select").selectOption("photographer");
    await page.getByTestId("resource-code-input").fill("PH-E2E-1");
    await page.getByTestId("resource-name-input").fill("Lead Photographer E2E");
    await page.getByTestId("create-resource-btn").click();
    await expect(page.getByTestId("studio-availability-table")).toContainText("PH-E2E-1");

    // Owner creates draft booking assigning both Room and Photographer
    await page.getByTestId("booking-code-input").fill("SB-E2E-001");
    await page.getByTestId("booking-session-type-input").fill("Bridal Lookbook E2E");
    await page.getByTestId("assign-resource-RM-E2E-1").check();
    await page.getByTestId("assign-resource-PH-E2E-1").check();
    await page.getByTestId("create-booking-btn").click();
    await expect(page.getByTestId("booking-status-SB-E2E-001")).toHaveText("DRAFT");

    // Owner confirms booking -> appears in calendar -> completes booking
    await page.getByTestId("confirm-booking-SB-E2E-001").click();
    await expect(page.getByTestId("booking-status-SB-E2E-001")).toHaveText("CONFIRMED");
    await expect(page.getByTestId("studio-availability-table")).toContainText("SB-E2E-001");

    await page.getByTestId("complete-booking-SB-E2E-001").click();
    await expect(page.getByTestId("booking-status-SB-E2E-001")).toHaveText("COMPLETED");

    // Staff RBAC check: Staff can create a draft booking, but Confirm button is hidden
    await signOutViaUi(page);
    await signInViaUi(page, "staff-a@e2e.studioflow.vn");
    await page.getByRole("button", { name: "Studio Scheduling" }).click();
    await expect(page.getByTestId("studio-scheduling-page")).toBeVisible();
    await expect(page.getByTestId("create-resource-btn")).toHaveCount(0);

    await page.getByTestId("booking-code-input").fill("SB-E2E-STAFF");
    await page.getByTestId("booking-session-type-input").fill("Staff Draft Shoot");
    await page.getByTestId("booking-starts-input").fill("2027-02-04T09:00");
    await page.getByTestId("booking-ends-input").fill("2027-02-04T11:00");
    await page.getByTestId("assign-resource-RM-E2E-1").check();
    await page.getByTestId("create-booking-btn").click();
    await expect(page.getByTestId("booking-status-SB-E2E-STAFF")).toHaveText("DRAFT");
    await expect(page.getByTestId("confirm-booking-SB-E2E-STAFF")).toHaveCount(0);
  });

  test("13. P10 Integrated Service Workflow: Package -> Booking -> Conflict -> Production -> Portal -> Operational Completion", async ({
    page,
    browser,
  }) => {
    // 1-2. Owner creates & publishes service package PKG-E2E-10 (2 edited / 2 delivered)
    await signInViaUi(page, "owner-a@e2e.studioflow.vn");
    await page.getByRole("button", { name: "Service Packages" }).click();
    await expect(page.getByTestId("service-packages-page")).toBeVisible();

    await page.getByTestId("pkg-code-input").fill("PKG-E2E-10");
    await page.getByTestId("pkg-name-input").fill("Bridal Integrated E2E");
    await page.getByTestId("pkg-duration-input").fill("120");
    await page.getByTestId("pkg-edited-input").fill("2");
    await page.getByTestId("pkg-delivered-input").fill("2");
    await page.getByTestId("pkg-price-input").fill("5000000");
    await page.getByTestId("pkg-customer-desc-input").fill("Full bridal photo service");
    await page.getByTestId("create-pkg-btn").click();
    await expect(page.getByTestId("pkg-status-PKG-E2E-10")).toHaveText("DRAFT");

    await page.getByTestId("publish-pkg-PKG-E2E-10").click();
    await expect(page.getByTestId("pkg-status-PKG-E2E-10")).toHaveText("ACTIVE");

    // 3-4. Staff creates service booking SVCBK-E2E-10 assigning Room + Photographer
    await signOutViaUi(page);
    await signInViaUi(page, "staff-a@e2e.studioflow.vn");
    await page.getByRole("button", { name: "Service Bookings" }).click();
    await expect(page.getByTestId("service-bookings-page")).toBeVisible();

    await page.getByTestId("svcbk-code-input").fill("SVCBK-E2E-10");
    await page.getByTestId("svcbk-starts-input").fill("2027-08-10T09:00");
    await page.getByTestId("svcbk-ends-input").fill("2027-08-10T11:00");
    await page.getByTestId("svcbk-res-RM-E2E-1").check();
    await page.getByTestId("svcbk-res-PH-E2E-1").check();
    await page.getByTestId("create-svcbk-btn").click();
    await expect(page.getByTestId("svcbk-status-SVCBK-E2E-10")).toHaveText("DRAFT");

    // Create a second overlapping draft booking to prove conflict rejection on confirm!
    await page.getByTestId("svcbk-code-input").fill("SVCBK-E2E-CONFLICT");
    await page.getByTestId("svcbk-starts-input").fill("2027-08-10T09:30");
    await page.getByTestId("svcbk-ends-input").fill("2027-08-10T11:30");
    await page.getByTestId("create-svcbk-btn").click();
    await expect(page.getByTestId("svcbk-status-SVCBK-E2E-CONFLICT")).toHaveText("DRAFT");

    // 5-6. Owner confirms SVCBK-E2E-10, and conflicting booking is REJECTED (409)
    await signOutViaUi(page);
    await signInViaUi(page, "owner-a@e2e.studioflow.vn");
    await page.getByRole("button", { name: "Service Bookings" }).click();
    await page.getByTestId("confirm-svcbk-SVCBK-E2E-10").click();
    await expect(page.getByTestId("svcbk-status-SVCBK-E2E-10")).toHaveText("CONFIRMED");

    await page.getByTestId("confirm-svcbk-SVCBK-E2E-CONFLICT").click();
    await expect(page.getByTestId("service-bookings-error")).toContainText("overlapping");

    // 7. Complete scheduled studio session
    await page.getByTestId("complete-session-SVCBK-E2E-10").click();
    await expect(page.getByTestId("service-bookings-notice")).toContainText("completed");

    // 8. Start Photo Production job
    await page.getByRole("button", { name: "Photo Production" }).click();
    await expect(page.getByTestId("photo-production-page")).toBeVisible();
    const bookingOptVal = await page
      .getByTestId("prod-booking-select")
      .locator("option", { hasText: "SVCBK-E2E-10" })
      .getAttribute("value");
    expect(bookingOptVal).toBeTruthy();
    await page.getByTestId("prod-booking-select").selectOption(bookingOptVal!);
    await page.getByTestId("create-prod-job-btn").click();
    await expect(page.getByTestId("prod-status-SVCBK-E2E-10")).toHaveText("NOT_STARTED");

    // 9-10. Create album, upload 2 photos, publish album, and issue customer access link
    const SYNTHETIC_PNG = Buffer.from(
      "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==",
      "base64",
    );
    await page.getByRole("button", { name: "Photo Delivery" }).click();
    await page.getByTestId("album-title-input").fill("P10 Final Bridal Album");
    await page.getByTestId("create-album-btn").click();
    await expect(page.getByTestId("album-detail-panel")).toContainText("P10 Final Bridal Album");

    await page.getByTestId("photo-file-input").setInputFiles({
      name: "p10_shot1.png",
      mimeType: "image/png",
      buffer: SYNTHETIC_PNG,
    });
    await page.getByTestId("upload-photo-btn").click();
    await expect(page.getByTestId("asset-row-p10_shot1.png")).toBeVisible();

    await page.getByTestId("photo-file-input").setInputFiles({
      name: "p10_shot2.png",
      mimeType: "image/png",
      buffer: SYNTHETIC_PNG,
    });
    await page.getByTestId("upload-photo-btn").click();
    await expect(page.getByTestId("asset-row-p10_shot2.png")).toBeVisible();

    await page.getByTestId("publish-album-btn").click();
    await expect(page.getByTestId("album-status-badge")).toHaveText("published");

    await page.getByTestId("generate-link-btn").click();
    const portalLinkEl = page.getByTestId("generated-portal-link");
    await expect(portalLinkEl).toBeVisible();
    const portalUrl = (await portalLinkEl.textContent())?.trim() ?? "";
    expect(portalUrl).toContain("/portal/albums/");

    // Link album, update edited count to 2, advance to ready_for_delivery
    await page.getByRole("button", { name: "Photo Production" }).click();
    await page
      .getByTestId("prod-album-select-SVCBK-E2E-10")
      .selectOption({ label: "P10 Final Bridal Album (published)" });
    await page.getByTestId("prod-link-album-SVCBK-E2E-10").click();
    await expect(page.getByTestId("photo-production-notice")).toContainText("Linked photo album");
    await page.getByTestId("prod-edited-input-SVCBK-E2E-10").fill("2");
    await page.getByTestId("prod-save-edited-SVCBK-E2E-10").click();
    await expect(page.getByTestId("photo-production-notice")).toContainText(
      "Updated edited photo count (2)",
    );

    await page.getByTestId("prod-advance-SVCBK-E2E-10").click();
    await expect(page.getByTestId("prod-status-SVCBK-E2E-10")).toHaveText("IN_PROGRESS");
    await page.getByTestId("prod-advance-SVCBK-E2E-10").click();
    await expect(page.getByTestId("prod-status-SVCBK-E2E-10")).toHaveText("READY_FOR_REVIEW");
    await page.getByTestId("prod-advance-SVCBK-E2E-10").click();
    await expect(page.getByTestId("prod-status-SVCBK-E2E-10")).toHaveText("READY_FOR_DELIVERY");
    await expect(page.getByTestId("prod-ready-SVCBK-E2E-10")).toBeVisible();

    // 11. Customer opens portal, sees delivery state, selects 1 favorite photo
    const custCtx = await browser.newContext();
    const custPage = await custCtx.newPage();
    try {
      await custPage.goto(portalUrl);
      await expect(custPage.getByTestId("portal-album-view")).toBeVisible();
      await expect(custPage.getByTestId("portal-delivery-state")).toContainText(
        "READY_FOR_DELIVERY",
      );
      await custPage.getByTestId("portal-fav-btn-p10_shot1.png").click();
      await expect(custPage.getByTestId("portal-favorite-count")).toHaveText("1 favorite(s)");

      // 12-14. Owner verifies favorite count & finalizes delivery -> operational completion!
      await page.reload();
      await page.getByRole("button", { name: "Photo Production" }).click();
      await expect(page.getByTestId("prod-favs-SVCBK-E2E-10")).toHaveText("1");
      await page.getByTestId("prod-deliver-SVCBK-E2E-10").click();
      await expect(page.getByTestId("prod-status-SVCBK-E2E-10")).toHaveText("DELIVERED");
      await expect(page.getByTestId("prod-op-status-SVCBK-E2E-10")).toHaveText("completed");
      await expect(page.getByTestId("prod-fin-status-SVCBK-E2E-10")).toHaveText(
        "unbilled_reference_only",
      );

      // Customer sees DELIVERED state after reload
      await custPage.reload();
      await expect(custPage.getByTestId("portal-delivery-state")).toContainText("DELIVERED");
    } finally {
      await custCtx.close();
    }
  });

  test("14. Notification Center, Preferences, Operations Dashboard & RBAC enforcement", async ({
    page,
  }) => {
    // 1. Owner signs in and opens Notification Center
    await loginAs(page, "owner-a@e2e.studioflow.vn");
    await page.getByRole("button", { name: "Notifications" }).click();
    await expect(page.getByTestId("notifications-page")).toBeVisible();

    // Scan reminders + process outbox -> unread notifications appear (from Scenarios 12-13!)
    await page.getByTestId("scan-reminders-btn").click();
    await expect(page.getByTestId("notifications-notice")).toContainText(
      "Operational reminder scan complete",
    );
    await page.getByTestId("process-outbox-btn").click();
    await expect(page.getByTestId("notifications-notice")).toContainText(
      "Processed outbox batch",
    );

    const unreadBadge = page.getByTestId("notifications-unread-badge");
    await expect(unreadBadge).not.toHaveText("Unread: 0");
    const firstMarkReadBtn = page.locator('[data-testid^="mark-read-btn-"]').first();
    await expect(firstMarkReadBtn).toBeVisible();
    await firstMarkReadBtn.click();
    await expect(page.getByTestId("notifications-notice")).toContainText(
      "Notification marked as read.",
    );

    // Owner updates simulated mock email notification preference
    await expect(page.getByTestId("notification-preferences-panel")).toBeVisible();
    await page.getByTestId("pref-email-studio_booking_confirmed").click();
    await expect(page.getByTestId("notifications-notice")).toContainText(
      "Notification preference updated",
    );

    // 2. Owner opens Operations Dashboard and verifies KPIs, financial disclaimer & filters
    await page.getByRole("button", { name: "Operations Dashboard" }).click();
    await expect(page.getByTestId("operations-dashboard-page")).toBeVisible();
    await expect(page.getByTestId("analytics-financial-disclaimer")).toContainText(
      "does not report verified revenue or profit",
    );
    await expect(page.getByTestId("analytics-kpi-grid")).toBeVisible();
    await page.getByTestId("analytics-resource-type-filter").selectOption("photographer");
    await page.getByTestId("analytics-refresh-btn").click();
    await expect(page.getByTestId("analytics-attention-panel")).toBeVisible();

    // 3. Sign out and verify Staff RBAC: Operations Dashboard hidden, Preferences hidden
    await page.getByRole("button", { name: "Sign out" }).click();
    await loginAs(page, "staff-a@e2e.studioflow.vn");
    await expect(page.getByRole("button", { name: "Operations Dashboard" })).toHaveCount(0);
    await page.getByRole("button", { name: "Notifications" }).click();
    await expect(page.getByTestId("notifications-page")).toBeVisible();
    await expect(page.getByTestId("notification-preferences-panel")).toHaveCount(0);
    await expect(page.getByTestId("notification-outbox-panel")).toHaveCount(0);
  });
});
