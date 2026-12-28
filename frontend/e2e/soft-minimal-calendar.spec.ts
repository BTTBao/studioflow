import { expect, test, type Page } from "@playwright/test";

const API_URL = process.env.E2E_API_URL ?? "http://127.0.0.1:8100";
const PASSWORD = process.env.E2E_TEST_PASSWORD ?? "E2eTestPass#2026!";

async function signIn(page: Page, email: string) {
  await page.goto("/");
  await page.getByTestId("login-email-input").fill(email);
  await page.getByTestId("login-password-input").fill(PASSWORD);
  await page.getByTestId("login-submit-btn").click();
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

function vnDateKey(dayOffset: number): string {
  return vnOffsetIso(dayOffset, 0, 0).slice(0, 10);
}

test.describe("Soft Minimal Shell & Calendar Craft QA", () => {
  test("1. Overlapping events, short duration, long Vietnamese name, conflict drawer, focus return & mobile sheet", async ({
    page,
    request,
  }) => {
    const loginRes = await request.post(`${API_URL}/api/v1/auth/login`, {
      data: { email: "owner-a@e2e.studioflow.vn", password: PASSWORD },
    });
    expect(loginRes.ok()).toBeTruthy();
    const { accessToken } = (await loginRes.json()) as { accessToken: string };
    const authHeaders = { Authorization: `Bearer ${accessToken}` };

    const suf = String(Date.now()).slice(-5);
    const room1Res = await request.post(`${API_URL}/api/v1/studio/resources`, {
      headers: authHeaders,
      data: { resourceType: "studio_room", code: `RM1-${suf}`, name: `Phòng A ${suf}` },
    });
    const room2Res = await request.post(`${API_URL}/api/v1/studio/resources`, {
      headers: authHeaders,
      data: { resourceType: "studio_room", code: `RM2-${suf}`, name: `Phòng B ${suf}` },
    });
    const room3Res = await request.post(`${API_URL}/api/v1/studio/resources`, {
      headers: authHeaders,
      data: { resourceType: "studio_room", code: `RM3-${suf}`, name: `Phòng C ${suf}` },
    });
    expect(room1Res.ok() && room2Res.ok() && room3Res.ok()).toBeTruthy();
    const room1 = (await room1Res.json()) as { id: string };
    const room2 = (await room2Res.json()) as { id: string };
    const room3 = (await room3Res.json()) as { id: string };

    const pkgRes = await request.post(`${API_URL}/api/v1/studio/packages`, {
      headers: authHeaders,
      data: {
        code: `PKG-CFT-${suf}`,
        name: "Gói Chụp Studio Craft",
        category: "wedding_studio",
        plannedDurationMinutes: 120,
        requiredSessionsCount: 1,
        includedEditedPhotosCount: 20,
        includedDeliveredPhotosCount: 20,
        includesMakeup: false,
        includesCostumeRental: false,
        costumeAllowanceCount: 0,
        referencePriceVnd: 5500000,
      },
    });
    expect(pkgRes.ok()).toBeTruthy();
    const pkg = (await pkgRes.json()) as { id: string; versions: Array<{ id: string }> };
    await request.post(
      `${API_URL}/api/v1/studio/packages/${pkg.id}/versions/${pkg.versions[0].id}/publish`,
      { headers: authHeaders },
    );

    const longCustRes = await request.post(`${API_URL}/api/v1/customers`, {
      headers: authHeaders,
      data: {
        fullName: "Nguyễn Thị Hoàng Phương Uyên Thảo",
        phone: `0988${suf}`,
        email: `uyenthao.${suf}@example.vn`,
      },
    });
    expect(longCustRes.ok()).toBeTruthy();
    const longCust = (await longCustRes.json()) as { id: string };

    const bk1Code = `CFT-OV1-${suf}`;
    const bk2Code = `CFT-OV2-${suf}`;
    const bkShortCode = `CFT-SH-${suf}`;

    // Overlapping confirmed shoot #1 (today 10:00–12:00, long Vietnamese customer name, will conflict with maintenance!)
    const bk1Res = await request.post(`${API_URL}/api/v1/studio/service-bookings`, {
      headers: authHeaders,
      data: {
        bookingCode: bk1Code,
        customerId: longCust.id,
        packageVersionId: pkg.versions[0].id,
        sessions: [
          {
            startsAt: vnOffsetIso(0, 10, 0),
            endsAt: vnOffsetIso(0, 12, 0),
            studioTimezone: "Asia/Ho_Chi_Minh",
            assignments: [{ resourceId: room1.id }],
          },
        ],
      },
    });
    const bk1 = (await bk1Res.json()) as { id: string; version: number };
    await request.post(`${API_URL}/api/v1/studio/service-bookings/${bk1.id}/confirm`, {
      headers: authHeaders,
      data: { expectedVersion: bk1.version },
    });

    // Overlapping draft shoot #2 (today 10:30–12:30, room2)
    await request.post(`${API_URL}/api/v1/studio/service-bookings`, {
      headers: authHeaders,
      data: {
        bookingCode: bk2Code,
        customerId: longCust.id,
        packageVersionId: pkg.versions[0].id,
        sessions: [
          {
            startsAt: vnOffsetIso(0, 10, 30),
            endsAt: vnOffsetIso(0, 12, 30),
            studioTimezone: "Asia/Ho_Chi_Minh",
            assignments: [{ resourceId: room2.id }],
          },
        ],
      },
    });

    // Short 30-min express shoot (today 14:00–14:30, room3)
    const bkShortRes = await request.post(`${API_URL}/api/v1/studio/service-bookings`, {
      headers: authHeaders,
      data: {
        bookingCode: bkShortCode,
        customerId: longCust.id,
        packageVersionId: pkg.versions[0].id,
        sessions: [
          {
            startsAt: vnOffsetIso(0, 14, 0),
            endsAt: vnOffsetIso(0, 14, 30),
            studioTimezone: "Asia/Ho_Chi_Minh",
            assignments: [{ resourceId: room3.id }],
          },
        ],
      },
    });
    const bkShort = (await bkShortRes.json()) as { id: string; version: number };
    await request.post(`${API_URL}/api/v1/studio/service-bookings/${bkShort.id}/confirm`, {
      headers: authHeaders,
      data: { expectedVersion: bkShort.version },
    });

    // Real backend unavailability block overlapping bk1 (11:00–13:00 on room1)
    const unavailRes = await request.post(
      `${API_URL}/api/v1/studio/resources/${room1.id}/unavailability`,
      {
        headers: authHeaders,
        data: {
          reasonType: "maintenance",
          startsAt: vnOffsetIso(0, 11, 0),
          endsAt: vnOffsetIso(0, 13, 0),
          notes: "Bảo trì đèn studio",
        },
      },
    );
    expect(unavailRes.ok()).toBeTruthy();

    // Open UI on desktop 1280x800 as Owner
    await page.setViewportSize({ width: 1280, height: 800 });
    await signIn(page, "owner-a@e2e.studioflow.vn");
    await expect(page.getByTestId("operations-dashboard-page")).toBeVisible({ timeout: 15000 });
    await page.getByTestId("nav-hub-bookings").click();
    await expect(page.getByTestId("booking-calendar-week-grid")).toBeVisible();

    // Verify conflict banner + colliding narrow cards + short 30-min card render cleanly
    await expect(page.getByTestId("cal-conflict-banner")).toBeVisible();
    const ev1 = page.getByTestId(`cal-event-${bk1Code}`);
    const ev2 = page.getByTestId(`cal-event-${bk2Code}`);
    const evShort = page.getByTestId(`cal-event-${bkShortCode}`);
    await expect(ev1).toBeVisible();
    await expect(ev2).toBeVisible();
    await expect(evShort).toBeVisible();
    await expect(ev1).toHaveAttribute("data-conflict", "true");
    await expect(ev1).toHaveAttribute("data-density", "narrow");
    await expect(evShort).toHaveAttribute("data-density", "short");

    // Click event -> Detail Drawer opens, Escape closes AND returns focus to exact trigger button!
    await ev1.click();
    await expect(page.getByTestId("booking-detail-drawer")).toBeVisible();
    await expect(page.getByTestId("drawer-conflict-alert")).toBeVisible();
    await expect(page.getByTestId("booking-drawer-close")).toBeFocused();
    await page.keyboard.press("Escape");
    await expect(page.getByTestId("booking-detail-drawer")).toHaveCount(0);
    await expect(ev1).toBeFocused();

    // Status filter on calendar filters draft vs confirmed cleanly
    await page.getByTestId("cal-status-select").selectOption("draft");
    await expect(page.getByTestId(`cal-event-${bk2Code}`)).toBeVisible();
    await expect(page.getByTestId(`cal-event-${bk1Code}`)).toHaveCount(0);
    await page.getByTestId("cal-clear-filters-btn").click();
    await expect(page.getByTestId(`cal-event-${bk1Code}`)).toBeVisible();

    // View mode switching & Prev/Next/Today controls
    await page.getByTestId("cal-view-day").click();
    await expect(page.getByTestId("booking-calendar-day-grid")).toBeVisible();
    const dayTitleBefore = await page.getByTestId("cal-range-title").textContent();
    await page.getByTestId("cal-next-btn").click();
    expect(await page.getByTestId("cal-range-title").textContent()).not.toBe(dayTitleBefore);
    await page.getByTestId("cal-today-btn").click();
    await expect(page.getByTestId("cal-range-title")).toHaveText(dayTitleBefore ?? "");
    await page.getByTestId("cal-view-month").click();
    await expect(page.getByTestId("booking-calendar-month-grid")).toBeVisible();
    await page.getByTestId("cal-view-week").click();

    // Inline form validation error placement + focus on end time
    await page.getByTestId("svcbk-starts-input").fill(`${vnDateKey(2)}T15:00`);
    await page.getByTestId("svcbk-ends-input").fill(`${vnDateKey(2)}T14:00`);
    await page.getByTestId("create-svcbk-btn").click();
    await expect(page.locator("#svcbk-time-error")).toBeVisible();
    await expect(page.getByTestId("svcbk-ends-input")).toBeFocused();

    // Mobile 390x844 Compact Daily Agenda, day switching, touch sheet & zero overflow
    await page.setViewportSize({ width: 390, height: 844 });
    await expect(page.getByTestId("booking-mobile-agenda")).toBeVisible();
    const mobileItem = page.getByTestId(`mobile-agenda-item-${bk1Code}`);
    await expect(mobileItem).toBeVisible();
    await mobileItem.click();
    await expect(page.getByTestId("booking-detail-drawer")).toBeVisible();
    await page.getByTestId("booking-drawer-close").click();
    await expect(page.getByTestId("booking-detail-drawer")).toHaveCount(0);

    const m390 = await page.evaluate(() => ({
      scrollWidth: document.documentElement.scrollWidth,
      innerWidth: window.innerWidth,
      topbarHeight: document.querySelector('[data-testid="app-topbar"]')?.getBoundingClientRect().height ?? 0,
    }));
    expect(m390.scrollWidth).toBeLessThanOrEqual(m390.innerWidth);
    expect(m390.topbarHeight).toBeLessThanOrEqual(80);

    // Small mobile 360x800 zero overflow
    await page.setViewportSize({ width: 360, height: 800 });
    const m360 = await page.evaluate(() => ({
      scrollWidth: document.documentElement.scrollWidth,
      innerWidth: window.innerWidth,
    }));
    expect(m360.scrollWidth).toBeLessThanOrEqual(m360.innerWidth);
  });

  test("2. Staff RBAC on Calendar & Detail Drawer hides unauthorized confirm/cancel actions", async ({
    page,
  }) => {
    await page.setViewportSize({ width: 1280, height: 800 });
    await signIn(page, "staff-a@e2e.studioflow.vn");
    await expect(page.getByTestId("my-work-home-page")).toBeVisible({ timeout: 15000 });

    await page.getByTestId("nav-hub-bookings").click();
    await expect(page.getByTestId("booking-calendar-panel")).toBeVisible();

    // Staff cannot confirm bookings (studio.service_booking:confirm is Owner/Manager only)
    const anyEvent = page.locator('[data-testid^="cal-event-"]').first();
    if ((await anyEvent.count()) > 0) {
      await anyEvent.click();
      await expect(page.getByTestId("booking-detail-drawer")).toBeVisible();
      await expect(page.locator('[data-testid^="drawer-confirm-"]')).toHaveCount(0);
      await expect(page.locator('[data-testid^="drawer-reschedule-"]')).toHaveCount(0);
      await page.keyboard.press("Escape");
      await expect(page.getByTestId("booking-detail-drawer")).toHaveCount(0);
    }
  });
});
