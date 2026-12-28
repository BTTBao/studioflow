import { expect, test, type Page } from "@playwright/test";

const API_URL = process.env.E2E_API_URL ?? "http://127.0.0.1:8100";
const PASSWORD = process.env.E2E_TEST_PASSWORD ?? "E2eTestPass#2026!";

// Minimal valid 1x1 JPEG image bytes for authentic upload/thumbnail/download verification
const TINY_JPEG_BYTES = Buffer.from(
  "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/wAALCAABAAEBAREA/8QAFAABAAAAAAAAAAAAAAAAAAAACf/EABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAD8AVN//2Q==",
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

test.describe("Batch C3 — Customer Portal & Service Journey (13-step E2E)", () => {
  test("Full 13-step client journey: public inquiry -> draft -> confirm -> journey link -> production -> album gallery -> favorites & download -> revocation", async ({
    page,
    browser,
    request,
  }) => {
    // -----------------------------------------------------------------------
    // 0. Setup published studio & published service package on Tenant A
    // -----------------------------------------------------------------------
    const loginA = await request.post(`${API_URL}/api/v1/auth/login`, {
      data: { email: "owner-a@e2e.studioflow.vn", password: PASSWORD },
    });
    expect(loginA.ok()).toBeTruthy();
    const tokenA = ((await loginA.json()) as { accessToken: string }).accessToken;
    const headersA = { Authorization: `Bearer ${tokenA}` };

    const suf = String(Date.now()).slice(-5);
    const slugA = `maison-c3-${suf}`;
    const svcSlug = `goi-prewedding-c3-${suf}`;

    expect(
      (
        await request.put(`${API_URL}/api/v1/public-site/profile`, {
          headers: headersA,
          data: {
            slug: slugA,
            displayName: "Maison Lụa Wedding C3",
            tagline: "Ảnh cưới tinh giản ánh sáng tự nhiên",
            contactPhone: "0901 234 567",
            contactEmail: "hello@maisonlua.vn",
            businessAddress: "42 Xuân Thủy, Thảo Điền, TP. Thủ Đức",
            openingHours: "09:00 – 20:00",
            socialLinks: { instagram: "https://instagram.com/maisonlua" },
          },
        })
      ).ok(),
    ).toBeTruthy();
    expect(
      (await request.post(`${API_URL}/api/v1/public-site/publish`, { headers: headersA })).ok(),
    ).toBeTruthy();

    const roomRes = await request.post(`${API_URL}/api/v1/studio/resources`, {
      headers: headersA,
      data: {
        code: `RM-C3-${suf}`,
        name: "Phòng Chụp Ánh Sáng 1",
        resourceType: "studio_room",
      },
    });
    expect(roomRes.status()).toBe(201);
    const room = (await roomRes.json()) as { id: string };

    const pkgRes = await request.post(`${API_URL}/api/v1/studio/packages`, {
      headers: headersA,
      data: {
        code: `C3-E2E-${suf}`,
        name: "Gói Pre-Wedding Ánh Sáng Tự Nhiên",
        category: "pre_wedding",
        customerDescription: "Buổi chụp nhẹ nhàng tại phòng ánh sáng tự nhiên cùng ekip stylist.",
        plannedDurationMinutes: 150,
        requiredSessionsCount: 1,
        includedEditedPhotosCount: 2,
        includedDeliveredPhotosCount: 2,
        includesMakeup: true,
        includesCostumeRental: false,
        costumeAllowanceCount: 0,
        referencePriceVnd: 12500000,
        notes: "INTERNAL MARGIN SECRET 40%",
        items: [
          {
            itemType: "deliverable",
            label: "Album lụa cao cấp 25x25cm",
            quantity: 1,
            isRequired: true,
          },
        ],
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

    // -----------------------------------------------------------------------
    // 1. Anonymous customer submits an online booking inquiry
    // -----------------------------------------------------------------------
    const anonInquiryCtx = await browser.newContext({ viewport: { width: 1280, height: 800 } });
    const anonInquiryPage = await anonInquiryCtx.newPage();
    let inquiryCode = "";
    const customerPhone = `0908${suf}8`;
    try {
      await anonInquiryPage.goto(`/s/${slugA}`, { waitUntil: "networkidle" });
      await anonInquiryPage.getByTestId(`public-service-inquire-btn-${svcSlug}`).click();
      await expect(anonInquiryPage.getByTestId("public-inquiry-page")).toBeVisible();
      await anonInquiryPage.getByTestId("public-inquiry-name-input").fill("Trần Thảo Nguyên");
      await anonInquiryPage.getByTestId("public-inquiry-phone-input").fill(customerPhone);
      await anonInquiryPage
        .getByTestId("public-inquiry-email-input")
        .fill(`thaonguyen${suf}@example.com`);
      await anonInquiryPage
        .getByTestId("public-inquiry-message-input")
        .fill("Mình muốn đặt lịch chụp concept ánh sáng sáng sớm.");
      await anonInquiryPage.getByTestId("public-inquiry-consent-checkbox").check();
      await anonInquiryPage.getByTestId("public-inquiry-submit-btn").click();
      await expect(anonInquiryPage.getByTestId("public-inquiry-confirmation")).toBeVisible();
      inquiryCode =
        (await anonInquiryPage.getByTestId("public-inquiry-code").textContent())?.trim() ?? "";
      expect(inquiryCode).toMatch(/^INQ-/);
    } finally {
      await anonInquiryCtx.close();
    }

    // -----------------------------------------------------------------------
    // 2 & 3. Authorized Owner receives inquiry & converts to DRAFT booking
    // -----------------------------------------------------------------------
    await signInViaUi(page, "owner-a@e2e.studioflow.vn");
    await page.getByTestId("nav-hub-bookings").click();
    await page.getByTestId("subtab-inquiries").click();
    await expect(page.getByTestId("booking-inquiries-page")).toBeVisible();

    await page.getByTestId(`inquiry-row-${inquiryCode}`).click();
    await expect(page.getByTestId("inquiry-detail-code")).toHaveText(inquiryCode);
    await page
      .getByTestId("inquiry-consult-notes-input")
      .fill("INTERNAL CONSULT NOTE: Đã tư vấn xong với khách.");
    await page.getByTestId("inquiry-mark-contacting-btn").click();
    await expect(page.getByTestId("inquiry-detail-status")).toHaveAttribute(
      "data-status",
      "contacting",
    );

    await page.getByTestId("inquiry-open-convert-btn").click();
    await page.getByTestId("inquiry-confirm-convert-btn").click();
    await expect(page.getByTestId("inquiry-detail-status")).toHaveAttribute(
      "data-status",
      "converted",
    );

    const bookingCode = `BK-${inquiryCode}`;

    // Assign studio room to the converted draft session before confirming (preserves P9 resource rules)
    const preListRes = await request.get(`${API_URL}/api/v1/studio/service-bookings?limit=50`, {
      headers: headersA,
    });
    const preList = (await preListRes.json()) as {
      items: Array<{
        id: string;
        bookingCode: string;
        customerId: string;
        version: number;
        sessions: Array<{
          isCurrent: boolean;
          studioBooking: { id: string; version: number };
        }>;
      }>;
    };
    const booked = preList.items.find((b) => b.bookingCode === bookingCode);
    expect(booked).toBeDefined();
    const draftStudioSession = booked!.sessions.find((s) => s.isCurrent)!.studioBooking;
    const assignRes = await request.patch(
      `${API_URL}/api/v1/studio/bookings/${draftStudioSession.id}`,
      {
        headers: headersA,
        data: {
          expectedVersion: draftStudioSession.version,
          assignments: [{ resourceId: room.id, roleLabel: "Phòng chụp" }],
        },
      },
    );
    expect(assignRes.ok()).toBeTruthy();

    // -----------------------------------------------------------------------
    // 4 & 5. Staff confirms booking (non-financial), saves prep notes & issues journey link
    // -----------------------------------------------------------------------
    await page.getByTestId("inquiry-open-bookings-btn").click();
    await expect(page.getByTestId("service-bookings-page")).toBeVisible();
    await expect(page.getByTestId(`svcbk-status-${bookingCode}`)).toHaveAttribute(
      "data-status",
      "DRAFT",
    );

    await page.getByTestId(`open-drawer-${bookingCode}`).click();
    await expect(page.getByTestId("booking-detail-drawer")).toBeVisible();

    // Confirm service booking via existing authorized non-financial workflow
    await page.getByTestId(`drawer-confirm-${bookingCode}`).click();
    await expect(page.getByTestId(`drawer-complete-${bookingCode}`)).toBeVisible({
      timeout: 15000,
    });

    // Save customer-visible preparation instructions
    await page
      .getByTestId("journey-prep-notes-input")
      .fill("Đến trước 15 phút, mang giày màu kem và tránh trang điểm đậm trước khi tới.");
    await page.getByTestId("journey-save-prep-btn").click();
    await expect(page.getByText("Đã lưu hướng dẫn")).toBeVisible();

    // Issue customer journey access link
    await page.getByTestId("journey-issue-link-btn").click();
    await expect(page.getByTestId("journey-issued-link-box")).toBeVisible();
    const portalFullUrl =
      (await page.getByTestId("journey-issued-portal-path").textContent())?.trim() ?? "";
    expect(portalFullUrl).toContain("/portal/journey/");
    expect(portalFullUrl).toContain("#grant=");

    // -----------------------------------------------------------------------
    // 6 & 7. Customer opens authorized portal -> verifies hash stripped, appointment,
    //        prep instructions, privacy isolation, and mobile zero-overflow
    // -----------------------------------------------------------------------
    const customerCtx = await browser.newContext({ viewport: { width: 1280, height: 800 } });
    const customerPage = await customerCtx.newPage();

    try {
      await customerPage.goto(portalFullUrl, { waitUntil: "networkidle" });
      await expect(customerPage.getByTestId("journey-portal-root")).toBeVisible({
        timeout: 15000,
      });

      // Verify raw `#grant=` credential is stripped immediately from URL hash
      const currentHash = await customerPage.evaluate(() => window.location.hash);
      expect(currentHash).toBe("");

      // Verify studio identity, greeting, confirmed stage, booking code & prep notes
      await expect(customerPage.getByTestId("journey-studio-name")).toHaveText(
        "Maison Lụa Wedding C3",
      );
      await expect(customerPage.getByTestId("journey-customer-greeting")).toContainText(
        "Trần Thảo Nguyên",
      );
      await expect(customerPage.getByTestId("journey-booking-code")).toContainText(bookingCode);
      await expect(customerPage.getByTestId("journey-stage-badge")).toContainText(
        "Sắp đến ngày chụp",
      );
      await expect(customerPage.getByTestId("journey-overview-prep")).toContainText(
        "mang giày màu kem",
      );

      // Verify zero staff navigation & zero sensitive internal data exposure
      await expect(customerPage.getByTestId("nav-hub-bookings")).toHaveCount(0);
      const bodyText = await customerPage.locator("body").innerText();
      expect(bodyText).not.toContain("INTERNAL MARGIN SECRET");
      expect(bodyText).not.toContain("INTERNAL CONSULT NOTE");
      expect(bodyText).not.toContain(customerPhone);

      // Check Appointments tab & deliverables
      await customerPage.getByTestId("journey-nav-appointments").click();
      await expect(customerPage.getByTestId("journey-appointments-section")).toBeVisible();
      await expect(customerPage.getByTestId("journey-session-1")).toBeVisible();
      await expect(customerPage.getByTestId("journey-appointments-section")).toContainText(
        "Album lụa cao cấp 25x25cm",
      );

      // Check Albums tab -> currently unavailable
      await customerPage.getByTestId("journey-nav-albums").click();
      await expect(customerPage.getByTestId("journey-album-empty")).toHaveAttribute(
        "data-availability",
        "unavailable",
      );

      // Verify mobile viewport (390x844) layout, bottom nav & zero horizontal overflow
      await customerPage.setViewportSize({ width: 390, height: 844 });
      await expect(customerPage.getByTestId("journey-mobile-nav-overview")).toBeVisible();
      const mobileOverflow = await customerPage.evaluate(
        () => document.documentElement.scrollWidth > window.innerWidth + 1,
      );
      expect(mobileOverflow).toBe(false);
      await customerPage.setViewportSize({ width: 1280, height: 800 });

      // ---------------------------------------------------------------------
      // 8 & 9. Staff completes session & updates real production progress ->
      //        Customer reloads and sees updated progress on Timeline & Overview
      // ---------------------------------------------------------------------
      await page.getByTestId(`drawer-complete-${bookingCode}`).click();
      await expect(page.getByTestId(`drawer-production-${bookingCode}`)).toBeVisible({
        timeout: 15000,
      });

      const jobRes = await request.post(`${API_URL}/api/v1/studio/production-jobs`, {
        headers: headersA,
        data: {
          serviceBookingId: booked!.id,
          notes: "INTERNAL RETOUCH NOTE SECRET",
        },
      });
      expect(jobRes.status()).toBe(201);
      let job = (await jobRes.json()) as { id: string; version: number };

      const tr1 = await request.post(
        `${API_URL}/api/v1/studio/production-jobs/${job.id}/transition`,
        {
          headers: headersA,
          data: { expectedVersion: job.version, targetStatus: "in_progress" },
        },
      );
      expect(tr1.ok()).toBeTruthy();
      job = (await tr1.json()) as { id: string; version: number };

      // Customer reloads -> sees real "Đang hậu kỳ bộ ảnh" progress
      await customerPage.reload({ waitUntil: "networkidle" });
      await customerPage.getByTestId("journey-nav-overview").click();
      await expect(customerPage.getByTestId("journey-stage-badge")).toContainText(
        "Đang hậu kỳ bộ ảnh",
      );
      await customerPage.getByTestId("journey-nav-timeline").click();
      await expect(
        customerPage.getByTestId("journey-milestone-production_in_progress"),
      ).toHaveAttribute("data-milestone-state", "current");

      // ---------------------------------------------------------------------
      // 10. Staff publishes album & explicitly authorizes customer access
      // ---------------------------------------------------------------------
      const albumRes = await request.post(`${API_URL}/api/v1/photo-albums`, {
        headers: headersA,
        data: {
          customerId: booked!.customerId,
          title: "Bộ Ảnh Pre-Wedding Thảo Nguyên",
          description: "Tuyển chọn những khung hình ánh sáng tự nhiên đẹp nhất.",
        },
      });
      expect(albumRes.status()).toBe(201);
      const album = (await albumRes.json()) as { id: string };

      const uploadRes = await request.post(`${API_URL}/api/v1/photo-albums/${album.id}/assets`, {
        headers: headersA,
        multipart: {
          file: {
            name: "prewedding-01.jpg",
            mimeType: "image/jpeg",
            buffer: TINY_JPEG_BYTES,
          },
        },
      });
      expect(uploadRes.status()).toBe(201);
      const asset = (await uploadRes.json()) as { id: string };
      expect(asset.id).toBeTruthy();

      const linkRes = await request.post(
        `${API_URL}/api/v1/studio/production-jobs/${job.id}/link-album`,
        {
          headers: headersA,
          data: { expectedVersion: job.version, photoAlbumId: album.id },
        },
      );
      expect(linkRes.ok()).toBeTruthy();

      expect(
        (
          await request.post(`${API_URL}/api/v1/photo-albums/${album.id}/publish`, {
            headers: headersA,
          })
        ).ok(),
      ).toBeTruthy();

      // Explicitly authorize album access for this specific customer journey grant
      const journeyIdMatch = /\/portal\/journey\/([0-9a-fA-F-]+)/.exec(portalFullUrl);
      expect(journeyIdMatch).not.toBeNull();
      const journeyId = journeyIdMatch![1];
      expect(
        (
          await request.post(
            `${API_URL}/api/v1/studio/service-bookings/${booked!.id}/journey-access/${journeyId}/authorize-album`,
            {
              headers: headersA,
              data: { allowDownload: true },
            },
          )
        ).ok(),
      ).toBeTruthy();

      // ---------------------------------------------------------------------
      // 11. Customer accesses gallery from Journey Portal, selects favorite & downloads
      // ---------------------------------------------------------------------
      await customerPage.reload({ waitUntil: "networkidle" });
      await customerPage.getByTestId("journey-nav-albums").click();
      await expect(customerPage.getByTestId(`journey-album-card-${album.id}`)).toBeVisible();
      await customerPage.getByTestId("journey-open-album-btn").click();

      // Existing secure CustomerPortalPage gallery renders with favorite & download controls
      await expect(customerPage.getByTestId("portal-album-view")).toBeVisible({ timeout: 15000 });
      await expect(customerPage.getByTestId("portal-album-title")).toHaveText(
        "Bộ Ảnh Pre-Wedding Thảo Nguyên",
      );

      // Toggle favorite
      await customerPage.getByTestId("portal-fav-btn-prewedding-01.jpg").click();
      await expect(customerPage.getByTestId("portal-favorite-count")).toHaveAttribute(
        "data-count",
        "1",
      );

      // Download authorized photo
      const [download] = await Promise.all([
        customerPage.waitForEvent("download"),
        customerPage.getByTestId("portal-download-btn-prewedding-01.jpg").click(),
      ]);
      expect(download.suggestedFilename()).toContain(".jpg");

      // Navigate cleanly back to Journey Portal
      await customerPage.getByTestId("portal-back-to-journey").click();
      await expect(customerPage.getByTestId("journey-albums-section")).toBeVisible({
        timeout: 15000,
      });

      // ---------------------------------------------------------------------
      // 12 & 13. Staff revokes journey access -> subsequent customer requests rejected!
      // ---------------------------------------------------------------------
      const revokeBtn = page.locator('[data-testid^="journey-revoke-btn-"]').first();
      await expect(revokeBtn).toBeVisible();
      await revokeBtn.click();
      await expect(page.getByText("Đã thu hồi")).toBeVisible({ timeout: 10000 });

      await customerPage.reload({ waitUntil: "networkidle" });
      await expect(customerPage.getByTestId("journey-portal-error")).toBeVisible({
        timeout: 15000,
      });
      await expect(customerPage.getByTestId("journey-portal-error")).toHaveAttribute(
        "data-error-code",
        "JOURNEY_ACCESS_REVOKED",
      );
      await expect(customerPage.getByTestId("journey-portal-error")).toContainText(
        "Quyền truy cập đã được thu hồi",
      );
    } finally {
      await customerCtx.close();
    }
  });
});
