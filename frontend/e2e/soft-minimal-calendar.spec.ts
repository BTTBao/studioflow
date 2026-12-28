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

function vnTodayIso(hh: number, mm = 0): string {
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
  return `${parts.year}-${parts.month}-${parts.day}T${String(hh).padStart(2, "0")}:${String(mm).padStart(2, "0")}:00+07:00`;
}

test.describe("Soft Minimal Shell & Calendar-First Booking Workspace", () => {
  test("1. Weekly, Daily, Monthly calendar navigation, resource filter, conflict indicator & detail drawer", async ({
    page,
    request,
  }) => {
    const loginRes = await request.post(`${API_URL}/api/v1/auth/login`, {
      data: { email: "owner-a@e2e.studioflow.vn", password: PASSWORD },
    });
    expect(loginRes.ok()).toBeTruthy();
    const { accessToken } = (await loginRes.json()) as { accessToken: string };
    const authHeaders = { Authorization: `Bearer ${accessToken}` };

    const codeSuffix = String(Date.now()).slice(-5);
    const roomCode = `RM-CAL-${codeSuffix}`;
    const bookingCode = `CAL-BK-${codeSuffix}`;

    // Create dedicated room & published package
    const roomRes = await request.post(`${API_URL}/api/v1/studio/resources`, {
      headers: authHeaders,
      data: {
        resourceType: "studio_room",
        code: roomCode,
        name: `Phòng Calendar ${codeSuffix}`,
      },
    });
    expect(roomRes.ok()).toBeTruthy();
    const room = (await roomRes.json()) as { id: string };

    const pkgRes = await request.post(`${API_URL}/api/v1/studio/packages`, {
      headers: authHeaders,
      data: {
        code: `PKG-CAL-${codeSuffix}`,
        name: "Gói Chụp Lịch Calendar",
        category: "wedding_studio",
        plannedDurationMinutes: 120,
        requiredSessionsCount: 1,
        includedEditedPhotosCount: 20,
        includedDeliveredPhotosCount: 20,
        includesMakeup: false,
        includesCostumeRental: false,
        costumeAllowanceCount: 0,
        referencePriceVnd: 5000000,
      },
    });
    expect(pkgRes.ok()).toBeTruthy();
    const pkg = (await pkgRes.json()) as { id: string; versions: Array<{ id: string }> };
    const pubRes = await request.post(
      `${API_URL}/api/v1/studio/packages/${pkg.id}/versions/${pkg.versions[0].id}/publish`,
      { headers: authHeaders },
    );
    expect(pubRes.ok()).toBeTruthy();

    const custRes = await request.get(`${API_URL}/api/v1/customers?limit=10`, {
      headers: authHeaders,
    });
    const custData = (await custRes.json()) as { items: Array<{ id: string }> };
    const customerId = custData.items[0].id;

    // Create & confirm a booking today 10:00-12:00
    const bkRes = await request.post(`${API_URL}/api/v1/studio/service-bookings`, {
      headers: authHeaders,
      data: {
        bookingCode,
        customerId,
        packageVersionId: pkg.versions[0].id,
        sessions: [
          {
            startsAt: vnTodayIso(10, 0),
            endsAt: vnTodayIso(12, 0),
            studioTimezone: "Asia/Ho_Chi_Minh",
            assignments: [{ resourceId: room.id }],
          },
        ],
      },
    });
    expect(bkRes.ok()).toBeTruthy();
    const bk = (await bkRes.json()) as { id: string; version: number };

    const confirmRes = await request.post(
      `${API_URL}/api/v1/studio/service-bookings/${bk.id}/confirm`,
      {
        headers: authHeaders,
        data: { expectedVersion: bk.version },
      },
    );
    expect(confirmRes.ok()).toBeTruthy();

    // Create a real backend unavailability block overlapping 11:00-13:00 on that room
    const unavailRes = await request.post(
      `${API_URL}/api/v1/studio/resources/${room.id}/unavailability`,
      {
        headers: authHeaders,
        data: {
          reasonType: "maintenance",
          startsAt: vnTodayIso(11, 0),
          endsAt: vnTodayIso(13, 0),
          notes: "Bảo trì đèn studio",
        },
      },
    );
    expect(unavailRes.ok()).toBeTruthy();

    // Open UI on desktop 1280x800
    await page.setViewportSize({ width: 1280, height: 800 });
    await signInOwner(page);
    await page.getByTestId("nav-hub-bookings").click();
    await expect(page.getByTestId("booking-calendar-panel")).toBeVisible();
    await expect(page.getByTestId("booking-calendar-week-grid")).toBeVisible();

    // Verify real backend conflict indicator banner & highlighted event
    await expect(page.getByTestId("cal-conflict-banner")).toBeVisible();
    const calEvent = page.getByTestId(`cal-event-${bookingCode}`);
    await expect(calEvent).toBeVisible();
    await expect(calEvent).toHaveAttribute("data-conflict", "true");

    // Click event -> Booking Detail Slide-Over Drawer opens with real conflict alert
    await calEvent.click();
    await expect(page.getByTestId("booking-detail-drawer")).toBeVisible();
    await expect(page.getByTestId("drawer-conflict-alert")).toBeVisible();

    // Escape closes drawer cleanly
    await page.keyboard.press("Escape");
    await expect(page.getByTestId("booking-detail-drawer")).toHaveCount(0);

    // Switch between Daily, Monthly, and Weekly views + Prev/Next/Today controls
    await page.getByTestId("cal-view-day").click();
    await expect(page.getByTestId("booking-calendar-day-grid")).toBeVisible();
    await expect(page.getByTestId(`cal-event-${bookingCode}`)).toBeVisible();

    const dayTitleBefore = await page.getByTestId("cal-range-title").textContent();
    await page.getByTestId("cal-next-btn").click();
    const dayTitleNext = await page.getByTestId("cal-range-title").textContent();
    expect(dayTitleNext).not.toBe(dayTitleBefore);
    await page.getByTestId("cal-today-btn").click();
    await expect(page.getByTestId("cal-range-title")).toHaveText(dayTitleBefore ?? "");

    await page.getByTestId("cal-view-month").click();
    await expect(page.getByTestId("booking-calendar-month-grid")).toBeVisible();

    await page.getByTestId("cal-view-week").click();
    await expect(page.getByTestId("booking-calendar-week-grid")).toBeVisible();

    // Resource filter hides non-matching type and shows matching studio_room
    await page.getByTestId("cal-res-type-makeup_artist").click();
    await expect(page.getByTestId(`cal-event-${bookingCode}`)).toHaveCount(0);
    await page.getByTestId("cal-res-type-studio_room").click();
    await expect(page.getByTestId(`cal-event-${bookingCode}`)).toBeVisible();

    // Mobile 390x844 Compact Daily Agenda & zero horizontal overflow
    await page.setViewportSize({ width: 390, height: 844 });
    await expect(page.getByTestId("booking-mobile-agenda")).toBeVisible();
    await expect(page.getByTestId(`mobile-agenda-item-${bookingCode}`)).toBeVisible();

    const mobileMetrics = await page.evaluate(() => {
      const topbar = document.querySelector('[data-testid="app-topbar"]');
      return {
        scrollWidth: document.documentElement.scrollWidth,
        innerWidth: window.innerWidth,
        topbarHeight: topbar ? topbar.getBoundingClientRect().height : 0,
      };
    });
    expect(mobileMetrics.scrollWidth).toBeLessThanOrEqual(mobileMetrics.innerWidth);
    expect(mobileMetrics.topbarHeight).toBeLessThanOrEqual(80);

    // Small mobile 360x800 zero horizontal overflow
    await page.setViewportSize({ width: 360, height: 800 });
    const smallMetrics = await page.evaluate(() => ({
      scrollWidth: document.documentElement.scrollWidth,
      innerWidth: window.innerWidth,
    }));
    expect(smallMetrics.scrollWidth).toBeLessThanOrEqual(smallMetrics.innerWidth);
  });
});
