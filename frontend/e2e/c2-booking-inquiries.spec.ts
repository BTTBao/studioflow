import { expect, test, type Page } from "@playwright/test";

const API_URL = process.env.E2E_API_URL ?? "http://127.0.0.1:8100";
const PASSWORD = process.env.E2E_TEST_PASSWORD ?? "E2eTestPass#2026!";

async function signInViaUi(page: Page, email: string) {
  await page.goto("/", { waitUntil: "domcontentloaded" });
  await expect(page.getByTestId("login-heading")).toBeVisible();
  await page.getByTestId("login-email-input").fill(email);
  await page.getByTestId("login-password-input").fill(PASSWORD);
  await page.getByTestId("login-submit-btn").click();
  await expect(page.getByTestId("session-role-badge")).toBeVisible({ timeout: 15000 });
}

test.describe("Batch C2 — Online Booking Inquiries & Draft Conversion", () => {
  test("1. Anonymous public inquiry -> Staff inbox review -> Draft booking conversion + RBAC & Tenant isolation", async ({
    page,
    browser,
    request,
  }) => {
    // 1. Setup published studio & published service package on Tenant A
    const loginA = await request.post(`${API_URL}/api/v1/auth/login`, {
      data: { email: "owner-a@e2e.studioflow.vn", password: PASSWORD },
    });
    expect(loginA.ok()).toBeTruthy();
    const tokenA = ((await loginA.json()) as { accessToken: string }).accessToken;
    const headersA = { Authorization: `Bearer ${tokenA}` };

    const suf = String(Date.now()).slice(-5);
    const slugA = `maison-c2-${suf}`;
    const svcSlug = `goi-studio-c2-${suf}`;

    expect(
      (
        await request.put(`${API_URL}/api/v1/public-site/profile`, {
          headers: headersA,
          data: {
            slug: slugA,
            displayName: "Maison Lụa Wedding C2",
            tagline: "Ảnh cưới tinh giản ánh sáng tự nhiên",
            contactPhone: "0901 234 567",
            socialLinks: {},
          },
        })
      ).ok(),
    ).toBeTruthy();
    expect(
      (await request.post(`${API_URL}/api/v1/public-site/publish`, { headers: headersA })).ok(),
    ).toBeTruthy();

    const pkgRes = await request.post(`${API_URL}/api/v1/studio/packages`, {
      headers: headersA,
      data: {
        code: `C2-E2E-${suf}`,
        name: "Gói Ảnh Cưới Studio C2",
        category: "wedding_studio",
        customerDescription: "Trọn gói chụp ảnh cưới tối giản tại studio.",
        plannedDurationMinutes: 120,
        requiredSessionsCount: 1,
        includedEditedPhotosCount: 25,
        includedDeliveredPhotosCount: 80,
        includesMakeup: true,
        includesCostumeRental: false,
        costumeAllowanceCount: 0,
        referencePriceVnd: 9200000,
        items: [],
      },
    });
    expect(pkgRes.status()).toBe(201);
    const pkgData = (await pkgRes.json()) as { id: string; versions: Array<{ id: string }> };
    expect(
      (
        await request.post(
          `${API_URL}/api/v1/studio/packages/${pkgData.id}/versions/${pkgData.versions[0].id}/publish`,
          { headers: headersA },
        )
      ).ok(),
    ).toBeTruthy();
    expect(
      (
        await request.put(`${API_URL}/api/v1/public-site/services/${pkgData.id}`, {
          headers: headersA,
          data: {
            publicSlug: svcSlug,
            isPublished: true,
            showReferencePrice: true,
          },
        })
      ).ok(),
    ).toBeTruthy();

    // 2. Anonymous visitor opens public website on mobile (390x844), navigates to booking inquiry form
    const anonCtx = await browser.newContext({ viewport: { width: 390, height: 844 } });
    const anonPage = await anonCtx.newPage();
    let inquiryCode = "";
    try {
      await anonPage.goto(`/s/${slugA}`, { waitUntil: "networkidle" });
      await expect(anonPage.getByTestId("public-studio-title")).toHaveText("Maison Lụa Wedding C2");

      // Navigate via Service Inquiry CTA (pre-selects the service)
      await anonPage.getByTestId(`public-service-inquire-btn-${svcSlug}`).click();
      await expect(anonPage.getByTestId("public-inquiry-page")).toBeVisible();
      await expect(anonPage.getByTestId("public-inquiry-service-select")).toHaveValue(svcSlug);

      // Mobile zero horizontal overflow check on public booking inquiry form
      const formOverflow = await anonPage.evaluate(
        () => document.documentElement.scrollWidth > window.innerWidth + 1,
      );
      expect(formOverflow).toBe(false);

      // Fill inquiry form and submit
      await anonPage.getByTestId("public-inquiry-name-input").fill("Phạm Ngọc Linh");
      await anonPage.getByTestId("public-inquiry-phone-input").fill(`0909${suf}9`);
      await anonPage.getByTestId("public-inquiry-email-input").fill(`linh${suf}@example.com`);
      await anonPage
        .getByTestId("public-inquiry-message-input")
        .fill("Mình muốn hỏi lịch chụp buổi sáng cuối tuần cho 2 người.");
      await anonPage.getByTestId("public-inquiry-consent-checkbox").check();
      await anonPage.getByTestId("public-inquiry-submit-btn").click();

      // Verify confirmation receipt clearly distinguishes inquiry from confirmed booking & hides PII
      await expect(anonPage.getByTestId("public-inquiry-confirmation")).toBeVisible();
      inquiryCode = (await anonPage.getByTestId("public-inquiry-code").textContent())?.trim() ?? "";
      expect(inquiryCode).toMatch(/^INQ-/);
      await expect(anonPage.getByTestId("public-inquiry-confirmation")).toContainText(
        "Đã tiếp nhận yêu cầu đặt lịch",
      );
      await expect(anonPage.getByTestId("public-inquiry-confirmation")).not.toContainText(
        "Đặt lịch thành công",
      );
      await expect(anonPage.getByTestId("public-inquiry-confirmation")).not.toContainText(
        `0909${suf}9`,
      );
    } finally {
      await anonCtx.close();
    }

    // 3. Authorized Staff reviews inquiry, marks Contacting, and converts to DRAFT booking
    await signInViaUi(page, "staff-a@e2e.studioflow.vn");
    await page.getByTestId("nav-hub-bookings").click();
    await page.getByTestId("subtab-inquiries").click();
    await expect(page.getByTestId("booking-inquiries-page")).toBeVisible();

    await page.getByTestId(`inquiry-row-${inquiryCode}`).click();
    await expect(page.getByTestId("inquiry-detail-code")).toHaveText(inquiryCode);
    await expect(page.getByTestId("inquiry-detail-name")).toHaveText("Phạm Ngọc Linh");

    await page
      .getByTestId("inquiry-consult-notes-input")
      .fill("Đã gọi khách xác nhận concept ánh sáng tự nhiên.");
    await page.getByTestId("inquiry-mark-contacting-btn").click();
    await expect(page.getByTestId("inquiry-detail-status")).toHaveAttribute(
      "data-status",
      "contacting",
    );

    // Convert to DRAFT service booking
    await page.getByTestId("inquiry-open-convert-btn").click();
    await expect(page.getByTestId("inquiry-convert-form")).toBeVisible();
    await page.getByTestId("inquiry-confirm-convert-btn").click();

    await expect(page.getByTestId("inquiry-detail-status")).toHaveAttribute(
      "data-status",
      "converted",
    );
    await expect(page.getByTestId("inquiry-converted-banner")).toContainText(`BK-${inquiryCode}`);

    // Open Service Bookings page and confirm the created booking is DRAFT (never auto-confirmed!)
    await page.getByTestId("inquiry-open-bookings-btn").click();
    await expect(page.getByTestId("service-bookings-page")).toBeVisible();
    await expect(page.getByTestId(`svcbk-status-BK-${inquiryCode}`)).toHaveAttribute(
      "data-status",
      "DRAFT",
    );

    // 4. Verify Cashier RBAC denial & Tenant B isolation via API
    const loginCashier = await request.post(`${API_URL}/api/v1/auth/login`, {
      data: { email: "cashier-a@e2e.studioflow.vn", password: PASSWORD },
    });
    const cashierToken = ((await loginCashier.json()) as { accessToken: string }).accessToken;
    const cashierRes = await request.get(`${API_URL}/api/v1/studio/inquiries`, {
      headers: { Authorization: `Bearer ${cashierToken}` },
    });
    expect(cashierRes.status()).toBe(403);

    const loginB = await request.post(`${API_URL}/api/v1/auth/login`, {
      data: { email: "owner-b@e2e.studioflow.vn", password: PASSWORD },
    });
    const tokenB = ((await loginB.json()) as { accessToken: string }).accessToken;
    const tenantBRes = await request.get(`${API_URL}/api/v1/studio/inquiries`, {
      headers: { Authorization: `Bearer ${tokenB}` },
    });
    expect(tenantBRes.ok()).toBeTruthy();
    const tenantBData = (await tenantBRes.json()) as { items: Array<{ inquiryCode: string }> };
    expect(tenantBData.items.some((i) => i.inquiryCode === inquiryCode)).toBe(false);
  });

  test("2. C2.1 visual & accessibility quality gate: error summary, visual service cards, copy code, contextual reject drawer & mobile list-to-detail", async ({
    page,
    browser,
    request,
  }) => {
    const loginA = await request.post(`${API_URL}/api/v1/auth/login`, {
      data: { email: "owner-a@e2e.studioflow.vn", password: PASSWORD },
    });
    expect(loginA.ok()).toBeTruthy();
    const tokenA = ((await loginA.json()) as { accessToken: string }).accessToken;
    const headersA = { Authorization: `Bearer ${tokenA}` };

    const suf = String(Date.now()).slice(-5);
    const slugA = `c21-gate-${suf}`;
    const svcSlug = `goi-c21-${suf}`;

    expect(
      (
        await request.put(`${API_URL}/api/v1/public-site/profile`, {
          headers: headersA,
          data: {
            slug: slugA,
            displayName: "Maison C2.1 Editorial",
            tagline: "Ảnh cưới ánh sáng tự nhiên",
            contactPhone: "0901 234 567",
            openingHours: "09:00 – 20:00",
            socialLinks: {},
          },
        })
      ).ok(),
    ).toBeTruthy();
    expect(
      (await request.post(`${API_URL}/api/v1/public-site/publish`, { headers: headersA })).ok(),
    ).toBeTruthy();

    const pkgRes = await request.post(`${API_URL}/api/v1/studio/packages`, {
      headers: headersA,
      data: {
        code: `C21-UX-${suf}`,
        name: "Gói Editorial C2.1",
        category: "wedding_studio",
        customerDescription: "Gói chụp ánh sáng tự nhiên tối giản.",
        plannedDurationMinutes: 150,
        requiredSessionsCount: 1,
        includedEditedPhotosCount: 24,
        includedDeliveredPhotosCount: 90,
        includesMakeup: true,
        includesCostumeRental: false,
        costumeAllowanceCount: 0,
        referencePriceVnd: 10800000,
        items: [],
      },
    });
    expect(pkgRes.status()).toBe(201);
    const pkgData = (await pkgRes.json()) as { id: string; versions: Array<{ id: string }> };
    expect(
      (
        await request.post(
          `${API_URL}/api/v1/studio/packages/${pkgData.id}/versions/${pkgData.versions[0].id}/publish`,
          { headers: headersA },
        )
      ).ok(),
    ).toBeTruthy();
    expect(
      (
        await request.put(`${API_URL}/api/v1/public-site/services/${pkgData.id}`, {
          headers: headersA,
          data: { publicSlug: svcSlug, isPublished: true, showReferencePrice: true },
        })
      ).ok(),
    ).toBeTruthy();

    // Public booking page UX: validation error summary, visual service cards, copy reference code
    const pubCtx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const pubPage = await pubCtx.newPage();
    let code = "";
    try {
      await pubPage.goto(`/s/${slugA}/book`, { waitUntil: "networkidle" });

      // Submitting empty form focuses accessible error summary
      await pubPage.getByTestId("public-inquiry-submit-btn").click();
      await expect(pubPage.getByTestId("public-inquiry-error-summary")).toBeVisible();
      await expect(pubPage.getByTestId("public-inquiry-error-summary")).toBeFocused();

      // Visual service card selection updates aria-checked & synced select
      const svcCard = pubPage.getByTestId(`public-inquiry-service-card-${svcSlug}`);
      await svcCard.click();
      await expect(svcCard).toHaveAttribute("aria-checked", "true");
      await expect(pubPage.getByTestId("public-inquiry-service-select")).toHaveValue(svcSlug);

      // Complete form and submit
      await pubPage.getByTestId("public-inquiry-name-input").fill("Vũ Minh Châu");
      await pubPage.getByTestId("public-inquiry-phone-input").fill(`0918${suf}1`);
      await pubPage.getByTestId("public-inquiry-consent-checkbox").check();
      await pubPage.getByTestId("public-inquiry-submit-btn").click();

      await expect(pubPage.getByTestId("public-inquiry-confirmation")).toBeVisible();
      code = (await pubPage.getByTestId("public-inquiry-code").textContent())?.trim() ?? "";
      expect(code).toMatch(/^INQ-/);

      // Copy code interaction updates button label
      const copyBtn = pubPage.getByTestId("public-inquiry-copy-code-btn");
      await copyBtn.click();
      await expect(copyBtn).toContainText("Đã sao chép");
    } finally {
      await pubCtx.close();
    }

    // Staff CRM Inbox: contextual reject drawer hidden by default, opens on click, closes on Escape + mobile list-to-detail
    await signInViaUi(page, "owner-a@e2e.studioflow.vn");
    await page.getByTestId("nav-hub-bookings").click();
    await page.getByTestId("subtab-inquiries").click();
    await page.getByTestId(`inquiry-row-${code}`).click();
    await expect(page.getByTestId("inquiry-detail-code")).toHaveText(code);

    // Rejection field is hidden until user explicitly clicks Reject
    await expect(page.getByTestId("inquiry-reject-panel")).toHaveCount(0);
    await page.getByTestId("inquiry-open-reject-btn").click();
    await expect(page.getByTestId("inquiry-reject-panel")).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.getByTestId("inquiry-reject-panel")).toHaveCount(0);

    // Mobile list-to-detail navigation + zero overflow at 390px
    await page.setViewportSize({ width: 390, height: 844 });
    await expect(page.getByTestId("inquiry-mobile-back-btn")).toBeVisible();
    await page.getByTestId("inquiry-mobile-back-btn").click();
    await expect(page.getByTestId(`inquiry-row-${code}`)).toBeVisible();
    const mobileListOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth + 1,
    );
    expect(mobileListOverflow).toBe(false);
  });
});
