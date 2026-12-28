import { expect, test, type Page } from "@playwright/test";

const API_URL = process.env.E2E_API_URL ?? "http://127.0.0.1:8100";
const PASSWORD = process.env.E2E_TEST_PASSWORD ?? "E2eTestPass#2026!";

// Minimal valid 1x1 PNG bytes for deterministic CI uploads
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

test.describe("Batch C1 — Multi-Tenant Public Studio Website", () => {
  test("1. Owner configures, previews draft, publishes, isolates draft edits, and serves two branded studio websites on desktop & mobile", async ({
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

    const loginB = await request.post(`${API_URL}/api/v1/auth/login`, {
      data: { email: "owner-b@e2e.studioflow.vn", password: PASSWORD },
    });
    expect(loginB.ok()).toBeTruthy();
    const tokenB = ((await loginB.json()) as { accessToken: string }).accessToken;
    const headersB = { Authorization: `Bearer ${tokenB}` };

    // Snapshot original Tenant A & B branding so we restore cleanly after test
    const origBrandA = (await (
      await request.get(`${API_URL}/api/v1/tenants/current/branding`, { headers: headersA })
    ).json()) as {
      studioName: string;
      primaryColor: string;
      accentColor: string;
      surfaceColor: string;
    };
    const origBrandB = (await (
      await request.get(`${API_URL}/api/v1/tenants/current/branding`, { headers: headersB })
    ).json()) as {
      studioName: string;
      primaryColor: string;
      accentColor: string;
      surfaceColor: string;
    };

    const suf = String(Date.now()).slice(-5);
    const slugA = `maison-lua-${suf}`;
    const slugB = `van-sang-${suf}`;

    try {
      // Configure distinct controlled branding:
      // Studio A: Warm Ivory & Beige Wedding Studio
      const patchA = await request.patch(`${API_URL}/api/v1/tenants/current/branding`, {
        headers: headersA,
        data: {
          studioName: "Maison Lụa Wedding",
          primaryColor: "#7B6148",
          accentColor: "#A68A6D",
          surfaceColor: "#FAF6F0",
        },
      });
      expect(patchA.ok()).toBeTruthy();

      // Studio B: Contemporary Muted Blue & Sage Creative Studio
      const patchB = await request.patch(`${API_URL}/api/v1/tenants/current/branding`, {
        headers: headersB,
        data: {
          studioName: "Vân Sáng Creative",
          primaryColor: "#33526B",
          accentColor: "#547A68",
          surfaceColor: "#F3F7F9",
        },
      });
      expect(patchB.ok()).toBeTruthy();

      // Create & publish 1 service package + 1 draft-only package for Studio A
      const pubPkgA = await request.post(`${API_URL}/api/v1/studio/packages`, {
        headers: headersA,
        data: {
          code: `C1-WED-${suf}`,
          name: "Gói Ảnh Cưới Studio Tinh Giản",
          category: "wedding_studio",
          customerDescription: "Trọn gói chụp ảnh cưới ánh sáng tự nhiên với phong cách biên tập.",
          plannedDurationMinutes: 180,
          requiredSessionsCount: 1,
          includedEditedPhotosCount: 30,
          includedDeliveredPhotosCount: 100,
          includesMakeup: true,
          includesCostumeRental: true,
          costumeAllowanceCount: 2,
          referencePriceVnd: 9500000,
          notes: "PRIVATE COST NOTE DO NOT EXPOSE",
          items: [
            {
              itemType: "deliverable",
              label: "Album photobook 25x35cm bọc vải linen",
              quantity: 1,
              isRequired: true,
            },
          ],
        },
      });
      expect(pubPkgA.status()).toBe(201);
      const pubPkgAData = (await pubPkgA.json()) as { id: string; versions: Array<{ id: string }> };
      expect(
        (
          await request.post(
            `${API_URL}/api/v1/studio/packages/${pubPkgAData.id}/versions/${pubPkgAData.versions[0].id}/publish`,
            { headers: headersA },
          )
        ).ok(),
      ).toBeTruthy();

      // Unpublished draft package on Studio A (must NEVER appear on public website)
      expect(
        (
          await request.post(`${API_URL}/api/v1/studio/packages`, {
            headers: headersA,
            data: {
              code: `C1-DRAFT-${suf}`,
              name: "Gói Nháp Nội Bộ Không Công Khai",
              category: "wedding_studio",
              plannedDurationMinutes: 60,
              requiredSessionsCount: 1,
              includedEditedPhotosCount: 5,
              includedDeliveredPhotosCount: 10,
              includesMakeup: false,
              includesCostumeRental: false,
              costumeAllowanceCount: 0,
              referencePriceVnd: 1500000,
              items: [],
            },
          })
        ).status(),
      ).toBe(201);

      // Owner A opens Website Settings in UI
      await signInViaUi(page, "owner-a@e2e.studioflow.vn");
      await page.getByTestId("nav-hub-admin").click();
      await page.getByTestId("subtab-website").click();
      await expect(page.getByTestId("public-website-settings-page")).toBeVisible();

      // Fill Studio A profile draft via UI
      await page.getByTestId("website-slug-input").fill(slugA);
      await page.getByTestId("website-display-name-input").fill("Maison Lụa Wedding");
      await page
        .getByTestId("website-tagline-input")
        .fill("Nghệ thuật ảnh cưới ánh sáng tự nhiên vượt thời gian");
      await page
        .getByTestId("website-description-input")
        .fill("Không gian chụp ảnh cưới tối giản, giàu cảm xúc tại Thảo Điền.");
      await page
        .getByTestId("website-about-story-input")
        .fill("Maison Lụa lưu giữ những khoảnh khắc tự nhiên nhất trong ngày trọng đại.");
      await page.getByTestId("website-phone-input").fill("0901 234 567");
      await page.getByTestId("website-email-input").fill("hello@maisonlua.vn");
      await page.getByTestId("website-address-input").fill("42 Xuân Thủy, Thảo Điền, TP. Thủ Đức");
      await page.getByTestId("website-hours-input").fill("09:00 - 20:00 hằng ngày");
      await page.getByTestId("website-save-draft-btn").click();
      await expect(page.getByTestId("website-settings-notice")).toContainText("Đã lưu bản nháp");

      // Upload a published portfolio image via UI
      await page.getByTestId("website-portfolio-file-input").setInputFiles({
        name: "bridal-sunlight.png",
        mimeType: "image/png",
        buffer: SYNTHETIC_PNG,
      });
      await page.getByTestId("website-portfolio-title-input").fill("Ánh nắng sớm mai");
      await page.getByTestId("website-portfolio-alt-input").fill("Cô dâu bên khung cửa sáng");
      await page.getByTestId("website-portfolio-upload-btn").click();
      await expect(page.getByTestId("website-settings-notice")).toContainText("EXIF/GPS");

      // Enable published service package with VND reference price via UI
      await page.getByTestId(`owner-svc-publish-C1-WED-${suf}`).check();
      await page.getByTestId(`owner-svc-price-C1-WED-${suf}`).check();
      await page.getByTestId(`owner-svc-save-C1-WED-${suf}`).click();
      await expect(page.getByTestId("website-settings-notice")).toContainText("Đã cập nhật hiển thị");

      // Owner Draft Preview shows noindex meta tag & draft preview banner
      await page.getByTestId("website-preview-btn").click();
      await expect(page.getByTestId("website-preview-modal")).toBeVisible();
      await expect(page.getByTestId("public-preview-banner")).toBeVisible();
      const robotsContent = await page.locator('meta[name="robots"]').getAttribute("content");
      expect(robotsContent).toContain("noindex");
      await page.locator(".ps-preview-close").click();
      await expect(page.getByTestId("website-preview-modal")).toBeHidden();

      // Anonymous visitor BEFORE publish -> Not Found (draft is private!)
      const anonCtx = await browser.newContext();
      const anonPage = await anonCtx.newPage();
      try {
        await anonPage.goto(`/s/${slugA}`, { waitUntil: "networkidle" });
        await expect(anonPage.getByTestId("public-studio-not-found")).toBeVisible();

        // Owner A publishes website
        await page.getByTestId("website-publish-btn").click();
        await expect(page.getByTestId("website-status-badge")).toContainText("Đang công khai");

        // Anonymous visitor now opens live Studio A website (NO login required!)
        await anonPage.goto(`/s/${slugA}`, { waitUntil: "networkidle" });
        await expect(anonPage.getByTestId("public-studio-site")).toBeVisible();
        await expect(anonPage.getByTestId("public-studio-title")).toHaveText("Maison Lụa Wedding");
        // Verify warm ivory & beige branding applied via CSS variables
        const primaryVarA = await anonPage
          .getByTestId("public-studio-site")
          .evaluate((el) => getComputedStyle(el).getPropertyValue("--ps-primary").trim().toLowerCase());
        expect(primaryVarA).toBe("#7b6148");
        // Zero admin chrome on public website
        await expect(anonPage.getByTestId("nav-hub-admin")).toHaveCount(0);
        // Published portfolio photo & lightbox interaction
        await expect(anonPage.getByTestId("public-portfolio-grid")).toContainText("Ánh nắng sớm mai");
        await anonPage.locator(".ps-gallery-btn").first().click();
        await expect(anonPage.getByTestId("public-lightbox")).toBeVisible();
        await anonPage.keyboard.press("Escape");
        await expect(anonPage.getByTestId("public-lightbox")).toBeHidden();

        // Published service package visible with VND reference price; draft package & private notes absent
        await expect(anonPage.getByTestId("public-services-grid")).toContainText(
          "Gói Ảnh Cưới Studio Tinh Giản",
        );
        await expect(anonPage.getByTestId("public-services-grid")).toContainText("9.500.000");
        await expect(anonPage.locator("body")).not.toContainText("Gói Nháp Nội Bộ Không Công Khai");
        await expect(anonPage.locator("body")).not.toContainText("PRIVATE COST NOTE");

        // Navigate to Service Detail
        await anonPage.locator('[data-testid^="public-service-detail-btn-"]').first().click();
        await expect(anonPage.getByTestId("public-service-detail-page")).toBeVisible();
        await expect(anonPage.getByTestId("public-service-detail-title")).toContainText(
          "Gói Ảnh Cưới Studio Tinh Giản",
        );

        // Draft edit on Studio A MUST NOT modify the live published site
        await page
          .getByTestId("website-display-name-input")
          .fill("TIÊU ĐỀ NHÁP CHƯA XUẤT BẢN");
        await page.getByTestId("website-save-draft-btn").click();
        await expect(page.getByTestId("website-unpublished-changes-badge")).toBeVisible();

        await anonPage.goto(`/s/${slugA}`, { waitUntil: "networkidle" });
        await expect(anonPage.getByTestId("public-studio-title")).toHaveText("Maison Lụa Wedding");

        // Configure & publish Studio B (Tenant B) via API -> verify strict multi-tenant isolation
        const pkgB = await request.post(`${API_URL}/api/v1/studio/packages`, {
          headers: headersB,
          data: {
            code: `C1-CRE-${suf}`,
            name: "Gói Chân Dung & Lookbook Thương Hiệu",
            category: "editorial",
            customerDescription: "Chụp ảnh chân dung cá nhân và bộ nhận diện thương hiệu.",
            plannedDurationMinutes: 120,
            requiredSessionsCount: 1,
            includedEditedPhotosCount: 15,
            includedDeliveredPhotosCount: 40,
            includesMakeup: false,
            includesCostumeRental: false,
            costumeAllowanceCount: 0,
            referencePriceVnd: 6200000,
            items: [],
          },
        });
        expect(pkgB.status()).toBe(201);
        const pkgBData = (await pkgB.json()) as { id: string; versions: Array<{ id: string }> };
        expect(
          (
            await request.post(
              `${API_URL}/api/v1/studio/packages/${pkgBData.id}/versions/${pkgBData.versions[0].id}/publish`,
              { headers: headersB },
            )
          ).ok(),
        ).toBeTruthy();

        expect(
          (
            await request.put(`${API_URL}/api/v1/public-site/profile`, {
              headers: headersB,
              data: {
                slug: slugB,
                displayName: "Vân Sáng Creative",
                tagline: "Ảnh chân dung & thương hiệu đương đại",
                contactPhone: "0909 888 777",
                socialLinks: { instagram: "https://instagram.com/vansang.creative" },
              },
            })
          ).ok(),
        ).toBeTruthy();
        expect(
          (
            await request.put(`${API_URL}/api/v1/public-site/services/${pkgBData.id}`, {
              headers: headersB,
              data: {
                publicSlug: "chan-dung-thuong-hieu",
                isPublished: true,
                showReferencePrice: false,
              },
            })
          ).ok(),
        ).toBeTruthy();
        expect(
          (await request.post(`${API_URL}/api/v1/public-site/publish`, { headers: headersB })).ok(),
        ).toBeTruthy();

        // Anonymous visitor opens Studio B on mobile (390x844) -> isolated branding, hidden price, zero overflow
        await anonPage.setViewportSize({ width: 390, height: 844 });
        await anonPage.goto(`/s/${slugB}`, { waitUntil: "networkidle" });
        await expect(anonPage.getByTestId("public-studio-title")).toHaveText("Vân Sáng Creative");
        const primaryVarB = await anonPage
          .getByTestId("public-studio-site")
          .evaluate((el) => getComputedStyle(el).getPropertyValue("--ps-primary").trim().toLowerCase());
        expect(primaryVarB).toBe("#33526b");
        await expect(anonPage.getByTestId("public-services-grid")).toContainText("Liên hệ báo giá");
        await expect(anonPage.locator("body")).not.toContainText("Maison Lụa");

        const hasHorizontalOverflow = await anonPage.evaluate(
          () => document.documentElement.scrollWidth > window.innerWidth + 1,
        );
        expect(hasHorizontalOverflow).toBe(false);

        // Mobile navigation drawer opens & navigates to Contact
        await anonPage.getByTestId("public-mobile-menu-btn").click();
        await expect(anonPage.getByTestId("public-mobile-nav")).toHaveClass(/is-open/);
        await anonPage.getByTestId("public-mobile-nav").getByText("Liên hệ").click();
        await expect(anonPage.getByTestId("public-contact-section")).toBeVisible();

        // Owner A unpublishes Studio A -> immediately 404 to anonymous visitor
        await page.getByTestId("website-unpublish-btn").click();
        await expect(page.getByTestId("website-status-badge")).toContainText("Đã tạm ẩn");
        await anonPage.goto(`/s/${slugA}`, { waitUntil: "networkidle" });
        await expect(anonPage.getByTestId("public-studio-not-found")).toBeVisible();
      } finally {
        await anonCtx.close();
      }
    } finally {
      // Restore original branding for Tenant A & Tenant B so subsequent E2E specs stay clean
      await request.patch(`${API_URL}/api/v1/tenants/current/branding`, {
        headers: headersA,
        data: {
          studioName: origBrandA.studioName,
          primaryColor: origBrandA.primaryColor,
          accentColor: origBrandA.accentColor,
          surfaceColor: origBrandA.surfaceColor,
        },
      });
      await request.patch(`${API_URL}/api/v1/tenants/current/branding`, {
        headers: headersB,
        data: {
          studioName: origBrandB.studioName,
          primaryColor: origBrandB.primaryColor,
          accentColor: origBrandB.accentColor,
          surfaceColor: origBrandB.surfaceColor,
        },
      });
    }
  });
});
