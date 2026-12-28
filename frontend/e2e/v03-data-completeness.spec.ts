import { expect, test, type Page } from "@playwright/test";

const API_URL = process.env.E2E_API_URL ?? "http://127.0.0.1:8100";
const PASSWORD = process.env.E2E_TEST_PASSWORD ?? "E2eTestPass#2026!";

async function signInOwner(page: Page) {
  await page.goto("/");
  await page.getByTestId("login-email-input").fill("owner-a@e2e.studioflow.vn");
  await page.getByTestId("login-password-input").fill(PASSWORD);
  await page.getByTestId("login-submit-btn").click();
  await expect(page.getByTestId("operations-dashboard-page")).toBeVisible({ timeout: 15000 });
}

function vnOffsetIso(dayOffset: number, hh: number, mm = 0): string {
  const now = new Date();
  const fmt = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Ho_Chi_Minh",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  });
  const parts: Record<string, string> = {};
  for (const p of fmt.formatToParts(now)) {
    if (p.type !== "literal") parts[p.type] = p.value;
  }
  const base = new Date(
    Date.UTC(Number(parts.year), Number(parts.month) - 1, Number(parts.day) + dayOffset),
  );
  const y = base.getUTCFullYear();
  const m = String(base.getUTCMonth() + 1).padStart(2, "0");
  const d = String(base.getUTCDate()).padStart(2, "0");
  return `${y}-${m}-${d}T${String(hh).padStart(2, "0")}:${String(mm).padStart(2, "0")}:00+07:00`;
}

test.describe("MVP v0.3 Data Completeness & Vietnamese Localization", () => {
  test("1. Calendar date-range query shows current week booking despite >100 newer historical bookings", async ({
    page,
    request,
  }) => {
    const loginRes = await request.post(`${API_URL}/api/v1/auth/login`, {
      data: { email: "owner-a@e2e.studioflow.vn", password: PASSWORD },
    });
    expect(loginRes.ok()).toBeTruthy();
    const { accessToken } = (await loginRes.json()) as { accessToken: string };
    const headers = { Authorization: `Bearer ${accessToken}` };

    const suf = String(Date.now()).slice(-5);
    const pkgRes = await request.post(`${API_URL}/api/v1/studio/packages`, {
      headers,
      data: {
        code: `V03-PKG-${suf}`,
        name: "Gói Chụp v0.3",
        category: "wedding_studio",
        plannedDurationMinutes: 90,
        requiredSessionsCount: 1,
        includedEditedPhotosCount: 10,
        includedDeliveredPhotosCount: 10,
        includesMakeup: false,
        includesCostumeRental: false,
        costumeAllowanceCount: 0,
        referencePriceVnd: 4000000,
      },
    });
    expect(pkgRes.ok()).toBeTruthy();
    const pkg = (await pkgRes.json()) as { id: string; versions: Array<{ id: string }> };
    await request.post(
      `${API_URL}/api/v1/studio/packages/${pkg.id}/versions/${pkg.versions[0].id}/publish`,
      { headers },
    );

    const custRes = await request.get(`${API_URL}/api/v1/customers?limit=5`, { headers });
    const customerId = ((await custRes.json()) as { items: Array<{ id: string }> }).items[0].id;

    // Create target booking in the current week FIRST (so it has an older created_at than 105 newer bookings!)
    const targetCode = `V03-WEEK-${suf}`;
    const targetRes = await request.post(`${API_URL}/api/v1/studio/service-bookings`, {
      headers,
      data: {
        bookingCode: targetCode,
        customerId,
        packageVersionId: pkg.versions[0].id,
        sessions: [
          {
            startsAt: vnOffsetIso(0, 15, 0),
            endsAt: vnOffsetIso(0, 16, 30),
            studioTimezone: "Asia/Ho_Chi_Minh",
            assignments: [],
          },
        ],
      },
    });
    expect(targetRes.ok()).toBeTruthy();

    // Seed 105 bookings in a prior month (60+ days ago) AFTER targetCode so without date-range filtering
    // targetCode would be pushed off page 1 (limit=50/100) by created_at DESC!
    for (let batch = 0; batch < 105; batch += 15) {
      await Promise.all(
        Array.from({ length: Math.min(15, 105 - batch) }, (_, j) => {
          const idx = batch + j;
          return request.post(`${API_URL}/api/v1/studio/service-bookings`, {
            headers,
            data: {
              bookingCode: `V03-OLD-${suf}-${idx}`,
              customerId,
              packageVersionId: pkg.versions[0].id,
              sessions: [
                {
                  startsAt: vnOffsetIso(-65 - (idx % 10), 9 + (idx % 6), 0),
                  endsAt: vnOffsetIso(-65 - (idx % 10), 10 + (idx % 6), 0),
                  studioTimezone: "Asia/Ho_Chi_Minh",
                  assignments: [],
                },
              ],
            },
          });
        }),
      );
    }

    await page.setViewportSize({ width: 1280, height: 800 });
    await signInOwner(page);
    await page.getByTestId("nav-hub-bookings").click();
    await expect(page.getByTestId("booking-calendar-week-grid")).toBeVisible();

    // Target booking MUST render on the current week calendar despite 105 newer bookings outside the window!
    await expect(page.getByTestId(`cal-event-${targetCode}`)).toBeVisible({ timeout: 15000 });
  });

  test("2. Server-side customer search finds Vietnamese customer beyond page 1 by name, phone, and email", async ({
    page,
    request,
  }) => {
    const loginRes = await request.post(`${API_URL}/api/v1/auth/login`, {
      data: { email: "owner-a@e2e.studioflow.vn", password: PASSWORD },
    });
    expect(loginRes.ok()).toBeTruthy();
    const { accessToken } = (await loginRes.json()) as { accessToken: string };
    const headers = { Authorization: `Bearer ${accessToken}` };

    const suf = String(Date.now()).slice(-4);
    // Seed 55 alphabetical 'Aaa ' customers so 'Đào Thị Thanh Xuân' sits beyond page 1 (limit=50)
    for (let batch = 0; batch < 55; batch += 15) {
      await Promise.all(
        Array.from({ length: Math.min(15, 55 - batch) }, (_, j) => {
          const idx = batch + j;
          return request.post(`${API_URL}/api/v1/customers`, {
            headers,
            data: {
              fullName: `Aaa Khách Mẫu ${suf}-${String(idx).padStart(2, "0")}`,
              phone: `096${suf}${String(idx).padStart(3, "0")}`,
              email: `sample.${suf}.${idx}@studioflow.vn`,
            },
          });
        }),
      );
    }

    const targetPhone = `+84 919-${suf}-888`;
    const targetEmail = `thanhxuan.${suf}@atelier.vn`;
    const targetCustRes = await request.post(`${API_URL}/api/v1/customers`, {
      headers,
      data: {
        fullName: "Đào Thị Thanh Xuân",
        phone: targetPhone,
        email: targetEmail,
      },
    });
    expect(targetCustRes.ok()).toBeTruthy();

    await page.setViewportSize({ width: 1280, height: 800 });
    await signInOwner(page);
    await page.getByTestId("nav-hub-customers").click();
    await expect(page.getByTestId("customers-table")).toBeVisible();

    // Confirm target is NOT on initial page 1
    await expect(page.getByTestId(`customer-row-${targetPhone}`)).toHaveCount(0);

    // 1. Accentless Vietnamese search (đ -> d) finds customer beyond page 1
    const searchInput = page.getByTestId("customer-search-input");
    await searchInput.fill("dao thi thanh xuan");
    await expect(page.getByTestId(`customer-row-${targetPhone}`)).toBeVisible({ timeout: 10000 });

    // 2. Normalized Vietnamese phone search ('0919<suf>888' matches '+84 919-<suf>-888')
    await searchInput.fill(`0919${suf}888`);
    await expect(page.getByTestId(`customer-row-${targetPhone}`)).toBeVisible({ timeout: 10000 });

    // 3. Email search
    await searchInput.fill(targetEmail);
    await expect(page.getByTestId(`customer-row-${targetPhone}`)).toBeVisible({ timeout: 10000 });

    // 4. Empty no-results state & clear button
    await searchInput.fill("khong-ton-tai-99999");
    await expect(page.getByTestId("customer-clear-search-btn")).toBeVisible({ timeout: 10000 });
    await page.getByTestId("customer-clear-search-btn").click();
    await expect(page.getByTestId("customers-table")).toBeVisible();
  });
});
