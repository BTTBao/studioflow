import { expect, test, type Page } from "@playwright/test";

const API_URL = process.env.E2E_API_URL ?? "http://127.0.0.1:8100";
const PASSWORD = process.env.E2E_TEST_PASSWORD ?? "E2eTestPass#2026!";

const SYNTHETIC_PNG = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==",
  "base64",
);

async function signInViaUi(page: Page, email: string) {
  await page.goto("/", { waitUntil: "domcontentloaded" });
  await expect(page.getByTestId("login-heading")).toBeVisible();
  await page.getByTestId("login-email-input").fill(email);
  await page.getByTestId("login-password-input").fill(PASSWORD);
  await page.getByTestId("login-submit-btn").click();
  await expect(page.getByTestId("session-role-badge")).toBeVisible({ timeout: 15000 });
}

test.describe("Batch C4 — Public DressRent Catalog & Rental Inquiry Workflow", () => {
  test("1. Conditional nav, public costume search/detail, non-binding mobile inquiry, live availability inspection & atomic draft order conversion", async ({
    page,
    browser,
    request,
  }) => {
    const suf = String(Date.now()).slice(-5);

    // 1. Setup Tenant A (DressRent studio) and Tenant B (Photography-only studio)
    const loginA = await request.post(`${API_URL}/api/v1/auth/login`, {
      data: { email: "owner-a@e2e.studioflow.vn", password: PASSWORD },
    });
    expect(loginA.ok()).toBeTruthy();
    const tokenA = ((await loginA.json()) as { accessToken: string }).accessToken;
    const headersA = { Authorization: `Bearer ${tokenA}` };

    const loginB = await request.post(`${API_URL}/api/v1/auth/login`, {
      data: { email: "owner-b@e2e.studioflow.vn", password: PASSWORD },
    });
    expect(loginB.ok()).toBeTruthy();
    const tokenB = ((await loginB.json()) as { accessToken: string }).accessToken;
    const headersB = { Authorization: `Bearer ${tokenB}` };

    const slugA = `maison-c4-${suf}`;
    const slugB = `photo-only-c4-${suf}`;
    const costumeSlug = `ao-dai-ngoc-trai-${suf}`;

    // Publish both public websites
    expect(
      (
        await request.put(`${API_URL}/api/v1/public-site/profile`, {
          headers: headersA,
          data: {
            slug: slugA,
            displayName: "Maison Lụa DressRent",
            tagline: "Ảnh cưới & Tủ trang phục lụa cao cấp",
            contactPhone: "0901 234 567",
            socialLinks: {},
          },
        })
      ).ok(),
    ).toBeTruthy();
    expect(
      (await request.post(`${API_URL}/api/v1/public-site/publish`, { headers: headersA })).ok(),
    ).toBeTruthy();

    expect(
      (
        await request.put(`${API_URL}/api/v1/public-site/profile`, {
          headers: headersB,
          data: {
            slug: slugB,
            displayName: "Vân Sáng Photo Only",
            tagline: "Studio chụp ảnh chân dung tối giản",
            contactPhone: "0908 765 432",
            socialLinks: {},
          },
        })
      ).ok(),
    ).toBeTruthy();
    expect(
      (await request.post(`${API_URL}/api/v1/public-site/publish`, { headers: headersB })).ok(),
    ).toBeTruthy();

    // Ensure Tenant B has zero published costumes -> must NOT show "Trang phục" nav!
    const existingCostumesB = (await (
      await request.get(`${API_URL}/api/v1/public-site/costumes`, { headers: headersB })
    ).json()) as Array<{ productId: string; publicSlug: string | null; isPublished: boolean }>;
    for (const c of existingCostumesB) {
      if (c.isPublished && c.publicSlug) {
        await request.put(`${API_URL}/api/v1/public-site/costumes/${c.productId}`, {
          headers: headersB,
          data: { publicSlug: c.publicSlug, isPublished: false, showReferencePrice: false },
        });
      }
    }

    // Create DressRent category, product, variants, and 2 physical assets (1 free, 1 reserved) on Tenant A
    const catRes = await request.post(`${API_URL}/api/v1/catalog/categories`, {
      headers: headersA,
      data: { name: `Áo Dài Cưới ${suf}`, slug: `ao-dai-c4-${suf}` },
    });
    expect(catRes.status()).toBe(201);
    const catData = (await catRes.json()) as { id: string };

    const prodRes = await request.post(`${API_URL}/api/v1/catalog/products`, {
      headers: headersA,
      data: {
        categoryId: catData.id,
        sku: `AD-C4-${suf}`,
        name: "Áo Dài Lụa Tơ Tằm Ngọc Trai",
        description: "Áo dài lụa thủ công đính ngọc trai tự nhiên.",
      },
    });
    expect(prodRes.status()).toBe(201);
    const prodData = (await prodRes.json()) as { id: string };

    const varS = await request.post(`${API_URL}/api/v1/catalog/variants`, {
      headers: headersA,
      data: {
        productId: prodData.id,
        variantCode: `AD-C4-${suf}-S`,
        sizeLabel: "S",
        color: "Kem ngọc trai",
      },
    });
    expect(varS.status()).toBe(201);

    const varM = await request.post(`${API_URL}/api/v1/catalog/variants`, {
      headers: headersA,
      data: {
        productId: prodData.id,
        variantCode: `AD-C4-${suf}-M`,
        sizeLabel: "M",
        color: "Kem ngọc trai",
      },
    });
    expect(varM.status()).toBe(201);
    const varMData = (await varM.json()) as { id: string };

    const freeAssetCode = `AD-FREE-${suf}`;
    const busyAssetCode = `AD-BUSY-${suf}`;

    const freeAssetRes = await request.post(`${API_URL}/api/v1/rental/assets`, {
      headers: headersA,
      data: {
        variantId: varMData.id,
        assetCode: freeAssetCode,
        sizeLabel: "M",
        conditionGrade: "excellent",
        notes: "Nội bộ: Chi phí nhập 9.5 triệu",
      },
    });
    expect(freeAssetRes.status()).toBe(201);

    const busyAssetRes = await request.post(`${API_URL}/api/v1/rental/assets`, {
      headers: headersA,
      data: {
        variantId: varMData.id,
        assetCode: busyAssetCode,
        sizeLabel: "M",
        conditionGrade: "good",
        notes: "Nội bộ: Đã có lịch giữ chỗ",
      },
    });
    expect(busyAssetRes.status()).toBe(201);
    const busyAssetData = (await busyAssetRes.json()) as { id: string };

    // Reserve AD-BUSY during requested rental dates (today + 5..7 days)
    const startDt = new Date(Date.now() + 5 * 86400_000);
    const endDt = new Date(Date.now() + 7 * 86400_000);
    const startDateIso = startDt.toISOString().slice(0, 10);
    const endDateIso = endDt.toISOString().slice(0, 10);

    const resvRes = await request.post(`${API_URL}/api/v1/rental/reservations`, {
      headers: headersA,
      data: {
        assetId: busyAssetData.id,
        startsAt: `${startDateIso}T02:00:00Z`,
        endsAt: `${endDateIso}T11:00:00Z`,
      },
    });
    expect(resvRes.status()).toBe(201);

    // Upload an authorized public portfolio image for Tenant A and publish the costume listing
    const uploadRes = await request.post(`${API_URL}/api/v1/public-site/assets`, {
      headers: headersA,
      multipart: {
        file: {
          name: "costume-cover.png",
          mimeType: "image/png",
          buffer: SYNTHETIC_PNG,
        },
        title: "Áo Dài Lụa Ngọc Trai",
        category: "wedding",
        altText: "Áo dài lụa ngọc trai cao cấp",
        isPublished: "true",
      },
    });
    expect(uploadRes.status()).toBe(201);
    const coverAsset = (await uploadRes.json()) as { id: string };

    const publishCostumeRes = await request.put(
      `${API_URL}/api/v1/public-site/costumes/${prodData.id}`,
      {
        headers: headersA,
        data: {
          publicSlug: costumeSlug,
          isPublished: true,
          showReferencePrice: true,
          referencePriceVnd: 1500000,
          referencePriceUnit: "per_day",
          publicDescription: "Chất liệu lụa tơ tằm mềm nhẹ, phù hợp lễ gia tiên và chụp studio.",
          coverAssetId: coverAsset.id,
          galleryAssetIds: [coverAsset.id],
          displayOrder: 1,
        },
      },
    );
    expect(publishCostumeRes.ok()).toBeTruthy();

    // 2. Verify Photography-only studio hides "Trang phục" nav item!
    const photoOnlyCtx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const photoOnlyPage = await photoOnlyCtx.newPage();
    try {
      await photoOnlyPage.goto(`/s/${slugB}`, { waitUntil: "networkidle" });
      await expect(photoOnlyPage.getByTestId("public-studio-title")).toHaveText(
        "Vân Sáng Photo Only",
      );
      await expect(photoOnlyPage.getByTestId("public-nav-costumes")).toHaveCount(0);
    } finally {
      await photoOnlyCtx.close();
    }

    // 3. Anonymous visitor browses DressRent catalog, searches, views detail & submits non-binding inquiry on mobile (390x844)
    const anonCtx = await browser.newContext({ viewport: { width: 390, height: 844 } });
    const anonPage = await anonCtx.newPage();
    let rentalInquiryCode = "";
    try {
      await anonPage.goto(`/s/${slugA}`, { waitUntil: "networkidle" });
      await expect(anonPage.getByTestId("public-studio-title")).toHaveText(
        "Maison Lụa DressRent",
      );
      await expect(anonPage.getByTestId("public-hero-costumes-btn")).toBeVisible();
      await anonPage.getByTestId("public-hero-costumes-btn").click();
      await expect(anonPage.getByTestId("public-costume-catalog-section")).toBeVisible();

      // Mobile zero overflow on catalog
      const catalogOverflow = await anonPage.evaluate(
        () => document.documentElement.scrollWidth > window.innerWidth + 1,
      );
      expect(catalogOverflow).toBe(false);

      // Server-side accent-insensitive search
      await anonPage.getByTestId("public-costume-search-input").fill("ao dai ngoc trai");
      await expect(anonPage.getByTestId(`public-costume-card-${costumeSlug}`)).toBeVisible({
        timeout: 10000,
      });

      // Product vs physical asset isolation: NEVER expose serials or internal notes publicly
      const catalogText =
        (await anonPage.getByTestId("public-costume-catalog-section").textContent()) ?? "";
      expect(catalogText).not.toContain(freeAssetCode);
      expect(catalogText).not.toContain(busyAssetCode);
      expect(catalogText).not.toContain("9.5 triệu");

      // Open costume detail, select size M, proceed to rental inquiry
      await anonPage.getByTestId(`public-costume-detail-btn-${costumeSlug}`).click();
      await expect(anonPage.getByTestId("public-costume-detail-section")).toBeVisible();
      await expect(anonPage.getByTestId("public-costume-detail-title")).toContainText(
        "Áo Dài Lụa Tơ Tằm Ngọc Trai",
      );
      await anonPage.getByTestId("public-costume-size-M").click();
      await anonPage.getByTestId("public-costume-detail-inquire-btn").click();

      await expect(anonPage.getByTestId("public-rental-inquiry-page")).toBeVisible();
      const formOverflow = await anonPage.evaluate(
        () => document.documentElement.scrollWidth > window.innerWidth + 1,
      );
      expect(formOverflow).toBe(false);

      // Fill & submit non-binding rental inquiry
      await anonPage.getByTestId("public-rental-start-date").fill(startDateIso);
      await anonPage.getByTestId("public-rental-end-date").fill(endDateIso);
      await anonPage.getByTestId("public-rental-name-input").fill("Lê Hoàng Mai");
      await anonPage.getByTestId("public-rental-phone-input").fill(`0918${suf}8`);
      await anonPage.getByTestId("public-rental-email-input").fill(`mai${suf}@example.com`);
      await anonPage
        .getByTestId("public-rental-notes-input")
        .fill("Muốn hẹn thử size M vào sáng thứ 6.");
      await anonPage.getByTestId("public-rental-consent-checkbox").check();
      await anonPage.getByTestId("public-rental-submit-btn").click();

      // Verify PII-free confirmation receipt & non-binding wording
      await expect(anonPage.getByTestId("public-rental-inquiry-confirmation")).toBeVisible();
      rentalInquiryCode =
        (await anonPage.getByTestId("public-rental-inquiry-code").textContent())?.trim() ?? "";
      expect(rentalInquiryCode).toMatch(/^RINQ-/);

      const receiptText =
        (await anonPage.getByTestId("public-rental-inquiry-confirmation").textContent()) ?? "";
      expect(receiptText).toContain("Đã tiếp nhận yêu cầu thuê trang phục");
      expect(receiptText).not.toContain("Đã xác nhận thuê trang phục");
      expect(receiptText).not.toContain(`0918${suf}8`);
    } finally {
      await anonCtx.close();
    }

    // 4. Staff reviews rental inquiry, inspects live availability (free vs busy), and converts to DRAFT rental order
    await signInViaUi(page, "staff-a@e2e.studioflow.vn");
    await page.getByTestId("nav-hub-bookings").click();
    await page.getByTestId("subtab-rental_inquiries").click();
    await expect(page.getByTestId("rental-inquiries-page")).toBeVisible();

    await page.getByTestId(`rental-inq-row-${rentalInquiryCode}`).click();
    await expect(page.getByTestId("rental-inq-detail-code")).toHaveText(rentalInquiryCode);
    await expect(page.getByTestId("rental-inq-detail-name")).toHaveText("Lê Hoàng Mai");

    await page
      .getByTestId("rental-inq-consult-notes-input")
      .fill("Đã gọi xác nhận lịch thử đồ sáng thứ 6.");
    await page.getByTestId("rental-inq-mark-contacting-btn").click();
    await expect(page.getByTestId("rental-inq-detail-status")).toHaveAttribute(
      "data-status",
      "contacting",
    );

    // Open draft conversion drawer & verify live physical asset availability!
    await page.getByTestId("rental-inq-open-convert-btn").click();
    await expect(page.getByTestId("rental-inq-convert-form")).toBeVisible();

    // AD-BUSY must be disabled because of real PostgreSQL AssetReservation; AD-FREE is enabled!
    await expect(page.getByTestId(`rental-inq-asset-chk-${busyAssetCode}`)).toBeDisabled();
    await expect(page.getByTestId(`rental-inq-asset-chk-${freeAssetCode}`)).toBeEnabled();
    await page.getByTestId(`rental-inq-asset-chk-${freeAssetCode}`).check();

    await page.getByTestId("rental-inq-confirm-convert-btn").click();
    await expect(page.getByTestId("rental-inq-detail-status")).toHaveAttribute(
      "data-status",
      "converted",
    );
    await expect(page.getByTestId("rental-inq-converted-banner")).toContainText(
      `RO-${rentalInquiryCode}`,
    );

    // Navigate to Draft Orders and confirm the created rental order is DRAFT (never auto-confirmed!)
    await page.getByTestId("rental-inq-open-orders-btn").click();
    await expect(page.getByText(`RO-${rentalInquiryCode}`).first()).toBeVisible({
      timeout: 10000,
    });

    // 5. Verify Cashier RBAC denial & Tenant B cross-tenant isolation
    const loginCashier = await request.post(`${API_URL}/api/v1/auth/login`, {
      data: { email: "cashier-a@e2e.studioflow.vn", password: PASSWORD },
    });
    const cashierToken = ((await loginCashier.json()) as { accessToken: string }).accessToken;
    const cashierListRes = await request.get(`${API_URL}/api/v1/rental/inquiries`, {
      headers: { Authorization: `Bearer ${cashierToken}` },
    });
    expect(cashierListRes.status()).toBe(403);

    const tenantBListRes = await request.get(`${API_URL}/api/v1/rental/inquiries`, {
      headers: headersB,
    });
    expect(tenantBListRes.ok()).toBeTruthy();
    const tenantBData = (await tenantBListRes.json()) as {
      items: Array<{ inquiryCode: string }>;
    };
    expect(tenantBData.items.some((x) => x.inquiryCode === rentalInquiryCode)).toBe(false);
  });
});
