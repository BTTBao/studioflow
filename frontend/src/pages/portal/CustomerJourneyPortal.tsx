import {
  useCallback,
  useEffect,
  useMemo,
  useState,
  type CSSProperties,
} from "react";
import {
  exchangeCustomerJourneyToken,
  fetchCustomerJourneyOverview,
  JourneyPortalError,
  openCustomerJourneyAlbumSession,
  resolvePublicApiUrl,
  studioFlowClient,
  type CustomerJourneyOverviewDTO,
  type JourneySessionDTO,
  type JourneyStageCode,
} from "../../api/client";
import { SfIcon, type SfIconName } from "../../components/ui/Icons";
import { CustomerPortalPage } from "../CustomerPortalPage";
import "../../styles/customer-portal.css";

type PortalSectionId = "overview" | "appointments" | "timeline" | "albums" | "contact";

const VALID_TABS: readonly PortalSectionId[] = [
  "overview",
  "appointments",
  "timeline",
  "albums",
  "contact",
];

// Consume and strip `#grant=...` fragment ONCE outside React StrictMode double-effects
// so raw credentials never linger in browser history or Referer headers.
const consumedTokensByJourney = new Map<string, string>();
function consumeJourneyGrantToken(journeyId: string): string | null {
  const existing = consumedTokensByJourney.get(journeyId);
  if (existing !== undefined) {
    return existing;
  }
  const hash = window.location.hash;
  if (hash.startsWith("#grant=")) {
    const raw = decodeURIComponent(hash.slice("#grant=".length)).trim();
    if (raw) {
      consumedTokensByJourney.set(journeyId, raw);
      const cleanUrl = `${window.location.pathname}${window.location.search}`;
      window.history.replaceState(null, "", cleanUrl);
      return raw;
    }
  }
  return null;
}

function readInitialTab(): PortalSectionId {
  try {
    const params = new URLSearchParams(window.location.search);
    const tab = params.get("tab") as PortalSectionId | null;
    if (tab && VALID_TABS.includes(tab)) {
      return tab;
    }
  } catch {
    // Ignore malformed query
  }
  return "overview";
}

interface StageCopy {
  label: string;
  badgeTone: "confirmed" | "progress" | "review" | "ready" | "delivered" | "neutral" | "cancelled";
  summary: string;
  timelineDesc: string;
}

const STAGE_COPY: Record<JourneyStageCode, StageCopy> = {
  inquiry_received: {
    label: "Đã tiếp nhận yêu cầu",
    badgeTone: "neutral",
    summary: "Studio đã tiếp nhận yêu cầu tư vấn dịch vụ của bạn.",
    timelineDesc: "Yêu cầu ban đầu đã được ghi nhận và chuyển cho đội ngũ tư vấn.",
  },
  draft_booking: {
    label: "Đang sắp xếp lịch chụp",
    badgeTone: "neutral",
    summary: "Lịch hẹn đang ở trạng thái dự kiến và chờ studio xác nhận chính thức.",
    timelineDesc: "Studio đang kiểm tra phòng chụp và ekip để chốt khung giờ phù hợp.",
  },
  confirmed_booking: {
    label: "Đã xác nhận lịch hẹn",
    badgeTone: "confirmed",
    summary: "Lịch chụp của bạn đã được studio xác nhận. Vui lòng xem hướng dẫn chuẩn bị trước buổi chụp.",
    timelineDesc: "Đặt lịch dịch vụ đã được xác nhận chính thức với đội ngũ studio.",
  },
  scheduled_session: {
    label: "Sắp đến ngày chụp",
    badgeTone: "confirmed",
    summary: "Buổi chụp của bạn đã có lịch cụ thể. Hãy kiểm tra thời gian, địa điểm và lưu ý chuẩn bị.",
    timelineDesc: "Lịch buổi chụp đã sẵn sàng với địa điểm và khung giờ cụ thể.",
  },
  completed_session: {
    label: "Đã hoàn tất buổi chụp",
    badgeTone: "progress",
    summary: "Buổi chụp đã hoàn thành. Bộ ảnh của bạn sẽ sớm bước sang công đoạn hậu kỳ.",
    timelineDesc: "Buổi chụp đã kết thúc trọn vẹn và chuyển sang khâu xử lý ảnh.",
  },
  production_in_progress: {
    label: "Đang hậu kỳ bộ ảnh",
    badgeTone: "progress",
    summary: "Đội ngũ hậu kỳ đang tinh chỉnh ánh sáng, màu sắc và lựa chọn ảnh cho bộ ảnh của bạn.",
    timelineDesc: "Ảnh đang được chọn lọc và chỉnh màu theo phong cách của studio.",
  },
  customer_review_available: {
    label: "Sẵn sàng xem trước & chọn ảnh",
    badgeTone: "review",
    summary: "Bản hậu kỳ đang trong bước rà soát. Khi bộ ảnh mở chia sẻ, bạn có thể chọn ảnh yêu thích tại mục Bộ ảnh.",
    timelineDesc: "Bộ ảnh đã sẵn sàng cho khâu kiểm duyệt và chọn ảnh yêu thích.",
  },
  album_ready: {
    label: "Bộ ảnh đã sẵn sàng",
    badgeTone: "ready",
    summary: "Bộ ảnh riêng tư của bạn đã được mở chia sẻ. Bạn có thể xem ảnh, thả tim và tải về ngay.",
    timelineDesc: "Thư viện ảnh riêng tư đã được xuất bản và cấp quyền truy cập cho bạn.",
  },
  delivered: {
    label: "Đã bàn giao bộ ảnh",
    badgeTone: "delivered",
    summary: "Toàn bộ dịch vụ và bàn giao ảnh đã hoàn tất. Cảm ơn bạn đã tin tưởng đồng hành cùng studio.",
    timelineDesc: "Studio đã hoàn tất bàn giao bộ ảnh chính thức.",
  },
  cancelled: {
    label: "Lịch hẹn đã hủy",
    badgeTone: "cancelled",
    summary: "Lịch đặt dịch vụ này đã được hủy. Vui lòng liên hệ trực tiếp với studio nếu bạn cần đặt lại lịch mới.",
    timelineDesc: "Lịch dịch vụ này đã dừng theo ghi nhận của studio.",
  },
};

const SESSION_STATUS_LABELS: Record<JourneySessionDTO["status"], { label: string; tone: string }> = {
  draft: { label: "Dự kiến", tone: "neutral" },
  confirmed: { label: "Đã xác nhận", tone: "confirmed" },
  completed: { label: "Đã hoàn thành", tone: "delivered" },
  cancelled: { label: "Đã hủy", tone: "cancelled" },
};

const SOCIAL_LABELS: Record<string, string> = {
  facebook: "Facebook",
  instagram: "Instagram",
  tiktok: "TikTok",
  zalo: "Zalo",
  website: "Website",
  maps: "Chỉ đường Google Maps",
};

function formatDateTimeVi(iso: string, timezone = "Asia/Ho_Chi_Minh"): string {
  try {
    return new Intl.DateTimeFormat("vi-VN", {
      timeZone: timezone,
      weekday: "long",
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
    }).format(new Date(iso));
  } catch {
    return iso;
  }
}

function formatTimeRangeVi(startIso: string, endIso: string, timezone = "Asia/Ho_Chi_Minh"): string {
  try {
    const startDate = new Date(startIso);
    const endDate = new Date(endIso);
    const datePart = new Intl.DateTimeFormat("vi-VN", {
      timeZone: timezone,
      weekday: "long",
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
    }).format(startDate);
    const timeFmt = new Intl.DateTimeFormat("vi-VN", {
      timeZone: timezone,
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
    });
    return `${datePart} · ${timeFmt.format(startDate)} – ${timeFmt.format(endDate)}`;
  } catch {
    return `${startIso} – ${endIso}`;
  }
}

function formatDateBadgeParts(iso: string, timezone = "Asia/Ho_Chi_Minh"): {
  month: string;
  day: string;
} {
  try {
    const d = new Date(iso);
    const day = new Intl.DateTimeFormat("vi-VN", {
      timeZone: timezone,
      day: "2-digit",
    }).format(d);
    const monthNum = new Intl.DateTimeFormat("vi-VN", {
      timeZone: timezone,
      month: "numeric",
    }).format(d);
    return { month: `Thg ${monthNum}`, day };
  } catch {
    return { month: "Ngày", day: "--" };
  }
}

function formatTimezoneLabel(tz: string): string {
  if (tz === "Asia/Ho_Chi_Minh" || tz === "Asia/Saigon") {
    return "Giờ Việt Nam (GMT+7)";
  }
  return tz;
}

function formatDurationVi(minutes: number): string {
  if (minutes < 60) return `${minutes} phút`;
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  return m > 0 ? `${h} giờ ${m} phút` : `${h} giờ`;
}

function getMonogram(name: string): string {
  const parts = name
    .trim()
    .split(/\s+/)
    .filter(Boolean);
  if (parts.length === 0) return "SF";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase();
}

const NAV_ITEMS: Array<{ id: PortalSectionId; label: string; mobileLabel: string; icon: SfIconName }> = [
  { id: "overview", label: "Tổng quan", mobileLabel: "Tổng quan", icon: "today" },
  { id: "appointments", label: "Lịch hẹn", mobileLabel: "Lịch hẹn", icon: "calendar" },
  { id: "timeline", label: "Hành trình", mobileLabel: "Hành trình", icon: "clock" },
  { id: "albums", label: "Bộ ảnh", mobileLabel: "Bộ ảnh", icon: "camera" },
  { id: "contact", label: "Liên hệ", mobileLabel: "Liên hệ", icon: "inbox" },
];

interface Props {
  journeyId: string;
}

export default function CustomerJourneyPortal({ journeyId }: Props) {
  const [overview, setOverview] = useState<CustomerJourneyOverviewDTO | null>(null);
  const [loading, setLoading] = useState(true);
  const [errorCode, setErrorCode] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<PortalSectionId>(readInitialTab);
  const [openedAlbumId, setOpenedAlbumId] = useState<string | null>(null);
  const [openingAlbumId, setOpeningAlbumId] = useState<string | null>(null);
  const [albumBridgeError, setAlbumBridgeError] = useState<string | null>(null);

  const loadJourney = useCallback(
    async (withExchange: boolean) => {
      setLoading(true);
      setErrorCode(null);
      setErrorMessage(null);
      try {
        if (withExchange) {
          const token = consumeJourneyGrantToken(journeyId);
          if (token) {
            await exchangeCustomerJourneyToken(journeyId, token);
          }
        }
        const data = await fetchCustomerJourneyOverview(journeyId);
        setOverview(data);
        document.title = `${data.studio.displayName} — Hành trình dịch vụ`;
      } catch (err) {
        setOverview(null);
        if (err instanceof JourneyPortalError) {
          setErrorCode(err.code);
          setErrorMessage(err.message);
        } else {
          setErrorCode("NETWORK_ERROR");
          setErrorMessage(
            err instanceof Error
              ? err.message
              : "Không thể kết nối để tải không gian khách hàng. Vui lòng thử lại.",
          );
        }
      } finally {
        setLoading(false);
      }
    },
    [journeyId],
  );

  useEffect(() => {
    void loadJourney(true);
  }, [loadJourney]);

  // Prevent indexing of private customer journey links
  useEffect(() => {
    let meta = document.querySelector('meta[name="robots"]') as HTMLMetaElement | null;
    const existed = Boolean(meta);
    const prevContent = meta?.getAttribute("content") ?? null;
    if (!meta) {
      meta = document.createElement("meta");
      meta.name = "robots";
      document.head.appendChild(meta);
    }
    meta.content = "noindex, nofollow";
    return () => {
      if (!meta) return;
      if (existed && prevContent !== null) {
        meta.content = prevContent;
      } else if (!existed) {
        meta.remove();
      }
    };
  }, []);

  const selectTab = useCallback((tab: PortalSectionId) => {
    setActiveTab(tab);
    setAlbumBridgeError(null);
    try {
      const url = new URL(window.location.href);
      if (tab === "overview") {
        url.searchParams.delete("tab");
      } else {
        url.searchParams.set("tab", tab);
      }
      window.history.replaceState(null, "", `${url.pathname}${url.search}`);
    } catch {
      // Ignore URL update errors
    }
    window.scrollTo({ top: 0, behavior: "smooth" });
  }, []);

  const handleOpenAlbum = useCallback(
    async (albumId: string) => {
      setOpeningAlbumId(albumId);
      setAlbumBridgeError(null);
      try {
        await openCustomerJourneyAlbumSession(journeyId, albumId);
        setOpenedAlbumId(albumId);
      } catch (err) {
        if (err instanceof JourneyPortalError && (err.code === "JOURNEY_ACCESS_REVOKED" || err.code === "JOURNEY_ACCESS_EXPIRED")) {
          setOverview(null);
          setErrorCode(err.code);
          setErrorMessage(err.message);
          return;
        }
        setAlbumBridgeError(
          err instanceof Error
            ? err.message
            : "Không thể mở bộ ảnh lúc này. Vui lòng liên hệ studio để kiểm tra quyền truy cập.",
        );
      } finally {
        setOpeningAlbumId(null);
      }
    },
    [journeyId],
  );

  const handleBackFromGallery = useCallback(() => {
    setOpenedAlbumId(null);
    setActiveTab("albums");
    void loadJourney(false);
  }, [loadJourney]);

  const brandStyle = useMemo<CSSProperties>(() => {
    if (!overview) return {};
    return {
      ["--cp-primary" as string]: overview.branding.primaryColor,
      ["--cp-primary-fg" as string]: overview.branding.primaryForegroundColor,
      ["--cp-accent" as string]: overview.branding.accentColor,
      ["--cp-surface" as string]: overview.branding.surfaceColor,
    };
  }, [overview]);

  // Seamless handoff into existing secure Photo Delivery gallery (ADR-009)
  if (openedAlbumId) {
    return (
      <CustomerPortalPage
        albumId={openedAlbumId}
        onBackToJourney={handleBackFromGallery}
      />
    );
  }

  // Loading state
  if (loading) {
    return (
      <div className="cp-root" data-testid="journey-portal-loading" role="status" aria-busy="true">
        <header className="cp-header">
          <div className="cp-container cp-header-inner">
            <div className="cp-skeleton" style={{ width: 190, height: 34 }} />
            <div className="cp-skeleton" style={{ width: 110, height: 28 }} />
          </div>
        </header>
        <main className="cp-main">
          <div className="cp-container cp-section-stack">
            <div className="cp-skeleton" style={{ width: "100%", height: 290, borderRadius: 20 }} />
            <div className="cp-overview-grid">
              <div className="cp-skeleton" style={{ width: "100%", height: 220 }} />
              <div className="cp-skeleton" style={{ width: "100%", height: 220 }} />
            </div>
          </div>
        </main>
      </div>
    );
  }

  // Expired, Revoked, Denied, or Error states
  if (!overview) {
    const isExpired = errorCode === "JOURNEY_ACCESS_EXPIRED";
    const isRevoked = errorCode === "JOURNEY_ACCESS_REVOKED";
    const isNetwork = errorCode === "NETWORK_ERROR";

    const title = isExpired
      ? "Liên kết hành trình đã hết hạn"
      : isRevoked
        ? "Quyền truy cập đã được thu hồi"
        : isNetwork
          ? "Không thể tải trang lúc này"
          : "Không thể xác thực liên kết truy cập";

    const body = isExpired
      ? "Đường dẫn cá nhân này đã quá thời hạn sử dụng để bảo vệ thông tin riêng tư của bạn. Vui lòng nhắn tin hoặc gọi trực tiếp cho studio để nhận liên kết mới."
      : isRevoked
        ? "Studio đã đóng hoặc thay thế liên kết truy cập này bằng một đường dẫn mới. Vui lòng kiểm tra liên kết mới nhất từ studio hoặc liên hệ để được cấp lại."
        : isNetwork
          ? errorMessage ?? "Đã xảy ra gián đoạn kết nối. Vui lòng thử tải lại trang."
          : "Đường dẫn có thể bị thiếu ký tự, đã hết hạn hoặc không còn hiệu lực. Vui lòng mở lại liên kết gốc do studio gửi cho bạn.";

    return (
      <div
        className="cp-root"
        data-testid="journey-portal-error"
        data-error-code={errorCode ?? "UNKNOWN"}
      >
        <main className="cp-state-shell">
          <section className="cp-state-card" aria-live="polite">
            <div
              className={`cp-state-icon ${isRevoked || isExpired ? "cp-state-icon--danger" : ""}`}
              aria-hidden="true"
            >
              <SfIcon name={isExpired ? "clock" : "lock"} size={26} />
            </div>
            <h1 className="cp-state-title">{title}</h1>
            <p className="cp-state-body">{body}</p>
            {isNetwork && (
              <button
                type="button"
                className="cp-btn cp-btn-primary"
                onClick={() => void loadJourney(false)}
              >
                Thử tải lại
              </button>
            )}
          </section>
        </main>
      </div>
    );
  }

  const stageInfo = STAGE_COPY[overview.journeyStage];
  const apiBase = studioFlowClient.getApiBaseUrl();
  const heroPhotoSrc =
    overview.albums[0]?.coverThumbnailUrl
      ? `${apiBase}${overview.albums[0].coverThumbnailUrl}`
      : overview.studio.heroImageUrl
        ? resolvePublicApiUrl(overview.studio.heroImageUrl)
        : null;

  const upcomingSession =
    overview.sessions.find((s) => s.status === "confirmed" || s.status === "draft") ??
    overview.sessions[0] ??
    null;

  const primaryAlbum = overview.albums[0] ?? null;

  // Determine single contextual primary action for the overview hero
  const heroPrimaryAction = (() => {
    if (
      (overview.albumAvailability === "ready" || overview.albumAvailability === "delivered") &&
      primaryAlbum
    ) {
      return {
        label: "Mở bộ ảnh của bạn",
        onClick: () => void handleOpenAlbum(primaryAlbum.albumId),
        busy: openingAlbumId === primaryAlbum.albumId,
        testId: "journey-hero-open-album",
      };
    }
    if (overview.journeyStage === "cancelled") {
      return {
        label: "Liên hệ studio",
        onClick: () => selectTab("contact"),
        busy: false,
        testId: "journey-hero-contact",
      };
    }
    if (
      overview.journeyStage === "production_in_progress" ||
      overview.journeyStage === "customer_review_available" ||
      overview.journeyStage === "completed_session"
    ) {
      return {
        label: "Theo dõi tiến độ hành trình",
        onClick: () => selectTab("timeline"),
        busy: false,
        testId: "journey-hero-timeline",
      };
    }
    return {
      label: "Xem lịch hẹn & lưu ý chuẩn bị",
      onClick: () => selectTab("appointments"),
      busy: false,
      testId: "journey-hero-appointments",
    };
  })();

  const socialEntries = Object.entries(overview.studio.socialLinks);

  return (
    <div
      className="cp-root"
      style={brandStyle}
      data-testid="journey-portal-root"
      data-journey-stage={overview.journeyStage}
    >
      <a href="#journey-main" className="cp-skip-link">
        Bỏ qua đến nội dung chính
      </a>

      {/* Editorial Masthead — Studio identity & quiet section navigation */}
      <header className="cp-header">
        <div className="cp-container cp-header-inner">
          <button
            type="button"
            className="cp-brand"
            onClick={() => selectTab("overview")}
          >
            {overview.branding.logoUrl ? (
              <img
                src={overview.branding.logoUrl}
                alt={`Logo ${overview.studio.displayName}`}
                width={38}
                height={38}
                className="cp-brand-logo"
              />
            ) : (
              <span className="cp-brand-monogram" aria-hidden="true">
                {getMonogram(overview.studio.displayName)}
              </span>
            )}
            <span className="cp-brand-text">
              <span className="cp-brand-name" data-testid="journey-studio-name" translate="no">
                {overview.studio.displayName}
              </span>
              <span className="cp-brand-sub">Không gian khách hàng riêng tư</span>
            </span>
          </button>

          <nav className="cp-nav-desktop" aria-label="Điều hướng không gian khách hàng">
            {NAV_ITEMS.map((item) => (
              <button
                key={item.id}
                type="button"
                className="cp-nav-tab"
                data-testid={`journey-nav-${item.id}`}
                aria-current={activeTab === item.id ? "page" : undefined}
                onClick={() => selectTab(item.id)}
              >
                <SfIcon name={item.icon} size={16} />
                <span>{item.label}</span>
              </button>
            ))}
          </nav>

          <span className="cp-booking-ref cp-num" data-testid="journey-booking-code">
            Mã lịch: <strong>{overview.booking.bookingCode}</strong>
          </span>
        </div>
      </header>

      <main id="journey-main" tabIndex={-1} className="cp-main">
        <div className="cp-container cp-section-stack">
          {albumBridgeError && (
            <div className="cp-inline-alert" role="alert" aria-live="polite">
              {albumBridgeError}
            </div>
          )}

          {/* ==============================================================
              SECTION 1: OVERVIEW
             ============================================================== */}
          {activeTab === "overview" && (
            <>
              <section className="cp-hero" data-testid="journey-overview-hero">
                <div className="cp-hero-copy">
                  <div>
                    <p className="cp-greeting" data-testid="journey-customer-greeting">
                      Xin chào, {overview.customer.greetingName}
                    </p>
                    <h1 className="cp-hero-title">{overview.packageSummary.packageName}</h1>
                    <div className="cp-hero-status-row">
                      <span
                        className={`cp-badge cp-badge--${stageInfo.badgeTone}`}
                        data-testid="journey-stage-badge"
                      >
                        <span className="cp-badge-dot" aria-hidden="true" />
                        {stageInfo.label}
                      </span>
                      {overview.booking.hasInquiryOrigin && overview.booking.inquiryCode && (
                        <span className="cp-booking-ref cp-num">
                          Từ yêu cầu {overview.booking.inquiryCode}
                        </span>
                      )}
                    </div>
                    <p className="cp-hero-desc">{stageInfo.summary}</p>
                  </div>

                  <div className="cp-hero-actions">
                    <button
                      type="button"
                      className="cp-btn cp-btn-primary"
                      data-testid={heroPrimaryAction.testId}
                      disabled={heroPrimaryAction.busy}
                      onClick={heroPrimaryAction.onClick}
                    >
                      {heroPrimaryAction.busy ? "Đang mở bộ ảnh…" : heroPrimaryAction.label}
                    </button>
                    {overview.studio.phone && (
                      <a
                        href={`tel:${overview.studio.phone.replace(/\s+/g, "")}`}
                        className="cp-btn cp-btn-secondary"
                      >
                        Gọi studio
                      </a>
                    )}
                  </div>
                </div>

                <div className="cp-hero-media">
                  {heroPhotoSrc ? (
                    <img
                      src={heroPhotoSrc}
                      alt={`Hình ảnh từ ${overview.studio.displayName}`}
                      width={640}
                      height={480}
                      fetchPriority="high"
                      crossOrigin={
                        overview.albums[0]?.coverThumbnailUrl ? "use-credentials" : undefined
                      }
                      referrerPolicy="no-referrer"
                      className="cp-hero-img"
                    />
                  ) : (
                    <div className="cp-hero-fallback">
                      <span className="cp-hero-fallback-mark" aria-hidden="true">
                        {getMonogram(overview.studio.displayName)}
                      </span>
                      <span className="cp-hero-fallback-caption">
                        {overview.studio.tagline ?? overview.studio.displayName}
                      </span>
                    </div>
                  )}
                </div>
              </section>

              <div className="cp-overview-grid">
                {/* Left Column: Highlighted Appointment + Preparation */}
                <section className="cp-panel" aria-labelledby="cp-overview-appt-heading">
                  <div className="cp-panel-header">
                    <h2 id="cp-overview-appt-heading" className="cp-panel-title">
                      {overview.sessions.length > 1 ? "Lịch chụp sắp tới" : "Thông tin buổi chụp"}
                    </h2>
                    <button
                      type="button"
                      className="cp-btn cp-btn-ghost"
                      onClick={() => selectTab("appointments")}
                    >
                      Xem đầy đủ
                    </button>
                  </div>

                  {upcomingSession ? (
                    <SessionCard session={upcomingSession} totalSessions={overview.sessions.length} />
                  ) : (
                    <p className="cp-panel-subtitle">
                      Chưa có lịch buổi chụp nào được ấn định. Studio sẽ cập nhật ngay khi thống nhất khung giờ.
                    </p>
                  )}

                  {overview.booking.preparationInstructions && (
                    <div className="cp-prep-box" style={{ marginTop: "1.15rem" }} data-testid="journey-overview-prep">
                      <p className="cp-prep-label">Lưu ý chuẩn bị từ studio</p>
                      <p className="cp-prep-text">{overview.booking.preparationInstructions}</p>
                    </div>
                  )}
                </section>

                {/* Right Column: Compact Journey & Album Teaser */}
                <div className="cp-section-stack" style={{ gap: "1.25rem" }}>
                  <section className="cp-panel" aria-labelledby="cp-overview-timeline-heading">
                    <div className="cp-panel-header">
                      <h2 id="cp-overview-timeline-heading" className="cp-panel-title">
                        Tiến độ hành trình
                      </h2>
                      <button
                        type="button"
                        className="cp-btn cp-btn-ghost"
                        onClick={() => selectTab("timeline")}
                      >
                        Chi tiết
                      </button>
                    </div>
                    <ol className="cp-mini-timeline">
                      {overview.timeline.map((step) => (
                        <li key={step.key}>
                          <span
                            className={`cp-mini-dot cp-mini-dot--${step.state}`}
                            aria-hidden="true"
                          />
                          <span
                            style={{
                              fontWeight: step.state === "current" ? 600 : 400,
                              color:
                                step.state === "upcoming"
                                  ? "var(--cp-muted)"
                                  : "var(--cp-ink)",
                            }}
                          >
                            {STAGE_COPY[step.key].label}
                          </span>
                        </li>
                      ))}
                    </ol>
                  </section>

                  <section className="cp-panel" aria-labelledby="cp-overview-album-heading">
                    <div className="cp-panel-header">
                      <h2 id="cp-overview-album-heading" className="cp-panel-title">
                        Bộ ảnh của bạn
                      </h2>
                      <button
                        type="button"
                        className="cp-btn cp-btn-ghost"
                        onClick={() => selectTab("albums")}
                      >
                        Mở mục ảnh
                      </button>
                    </div>

                    {primaryAlbum ? (
                      <div style={{ display: "flex", flexDirection: "column", gap: "0.85rem" }}>
                        <p style={{ margin: 0, fontWeight: 600 }}>{primaryAlbum.title}</p>
                        <p style={{ margin: 0, fontSize: "0.88rem", color: "var(--cp-muted)" }} className="cp-num">
                          {primaryAlbum.photoCount} ảnh · {primaryAlbum.favoriteCount} ảnh yêu thích
                        </p>
                        <button
                          type="button"
                          className="cp-btn cp-btn-primary"
                          disabled={openingAlbumId === primaryAlbum.albumId}
                          onClick={() => void handleOpenAlbum(primaryAlbum.albumId)}
                        >
                          {openingAlbumId === primaryAlbum.albumId
                            ? "Đang mở bộ ảnh…"
                            : "Xem bộ ảnh & chọn ảnh yêu thích"}
                        </button>
                      </div>
                    ) : (
                      <p style={{ margin: 0, fontSize: "0.9rem", color: "var(--cp-muted)" }}>
                        {overview.albumAvailability === "preparing"
                          ? "Studio đang hoàn thiện hậu kỳ. Bộ ảnh sẽ xuất hiện ngay khi sẵn sàng chia sẻ."
                          : overview.albumAvailability === "access_revoked"
                            ? "Quyền truy cập thư viện ảnh hiện đang tạm đóng. Vui lòng liên hệ studio nếu bạn cần mở lại."
                            : "Bộ ảnh sẽ được mở tại đây sau khi hoàn tất buổi chụp và khâu chỉnh sửa."}
                      </p>
                    )}
                  </section>
                </div>
              </div>
            </>
          )}

          {/* ==============================================================
              SECTION 2: MY APPOINTMENTS
             ============================================================== */}
          {activeTab === "appointments" && (
            <section className="cp-section-stack" data-testid="journey-appointments-section">
              <div className="cp-page-head">
                <h1 className="cp-page-title">Lịch hẹn của bạn</h1>
                <p className="cp-page-lead">
                  Thông tin thời gian, địa điểm và lưu ý chuẩn bị cho gói{" "}
                  <strong>{overview.packageSummary.packageName}</strong>.
                </p>
              </div>

              <div className="cp-panel">
                <div className="cp-panel-header">
                  <h2 className="cp-panel-title">
                    Các buổi chụp hiện tại ({overview.sessions.length})
                  </h2>
                </div>
                {overview.sessions.length > 0 ? (
                  <div className="cp-session-list">
                    {overview.sessions.map((session) => (
                      <SessionCard
                        key={`${session.sessionSequence}-${session.startsAt}`}
                        session={session}
                        totalSessions={overview.sessions.length}
                      />
                    ))}
                  </div>
                ) : (
                  <p className="cp-panel-subtitle">
                    Chưa có lịch buổi chụp cụ thể. Vui lòng liên hệ studio để xác nhận thời gian.
                  </p>
                )}
              </div>

              <div className="cp-panel">
                <div className="cp-panel-header">
                  <h2 className="cp-panel-title">Chi tiết gói dịch vụ & chuẩn bị</h2>
                </div>
                {overview.packageSummary.customerDescription && (
                  <p style={{ margin: "0 0 1rem", color: "var(--cp-muted)" }}>
                    {overview.packageSummary.customerDescription}
                  </p>
                )}

                <div className="cp-package-grid cp-num">
                  <div className="cp-package-stat">
                    <span className="cp-package-stat-label">Số buổi chụp</span>
                    <span className="cp-package-stat-value">
                      {overview.packageSummary.requiredSessionsCount} buổi
                    </span>
                  </div>
                  {overview.packageSummary.plannedDurationMinutes && (
                    <div className="cp-package-stat">
                      <span className="cp-package-stat-label">Thời lượng dự kiến</span>
                      <span className="cp-package-stat-value">
                        {formatDurationVi(overview.packageSummary.plannedDurationMinutes)}
                      </span>
                    </div>
                  )}
                  {overview.packageSummary.includedEditedPhotosCount > 0 && (
                    <div className="cp-package-stat">
                      <span className="cp-package-stat-label">Ảnh chỉnh sửa bao gồm</span>
                      <span className="cp-package-stat-value">
                        {overview.packageSummary.includedEditedPhotosCount} ảnh
                      </span>
                    </div>
                  )}
                  <div className="cp-package-stat">
                    <span className="cp-package-stat-label">Trang điểm & trang phục</span>
                    <span className="cp-package-stat-value">
                      {overview.packageSummary.includesMakeup &&
                      overview.packageSummary.includesCostumeRental
                        ? "Có trang điểm & trang phục"
                        : overview.packageSummary.includesMakeup
                          ? "Bao gồm trang điểm"
                          : overview.packageSummary.includesCostumeRental
                            ? "Bao gồm trang phục"
                            : "Theo thỏa thuận gói"}
                    </span>
                  </div>
                </div>

                {overview.packageSummary.highlights.length > 0 && (
                  <div style={{ marginBottom: "1.25rem" }}>
                    <p className="cp-prep-label">Hạng mục bao gồm trong gói</p>
                    <ul className="cp-highlights-list">
                      {overview.packageSummary.highlights.map((item) => (
                        <li key={item}>
                          <span className="cp-highlights-bullet" aria-hidden="true" />
                          <span>{item}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                <div className="cp-prep-box" data-testid="journey-preparation-box">
                  <p className="cp-prep-label">Hướng dẫn chuẩn bị trước buổi chụp</p>
                  {overview.booking.preparationInstructions ? (
                    <p className="cp-prep-text">{overview.booking.preparationInstructions}</p>
                  ) : (
                    <p style={{ margin: 0, fontSize: "0.9rem", color: "var(--cp-muted)" }}>
                      Studio chưa thêm lưu ý chuẩn bị riêng cho lịch hẹn này. Bạn nên đến sớm khoảng 15 phút để ổn định trang phục và ánh sáng.
                    </p>
                  )}
                </div>
              </div>
            </section>
          )}

          {/* ==============================================================
              SECTION 3: SERVICE JOURNEY TIMELINE
             ============================================================== */}
          {activeTab === "timeline" && (
            <section className="cp-section-stack" data-testid="journey-timeline-section">
              <div className="cp-page-head">
                <h1 className="cp-page-title">Hành trình dịch vụ</h1>
                <p className="cp-page-lead">
                  Trạng thái được cập nhật trực tiếp theo tiến độ thực tế tại studio.
                </p>
              </div>

              <div className="cp-panel">
                <ol className="cp-timeline">
                  {overview.timeline.map((milestone, index) => {
                    const info = STAGE_COPY[milestone.key];
                    return (
                      <li
                        key={milestone.key}
                        className={`cp-timeline-item cp-timeline-item--${milestone.state}`}
                        data-testid={`journey-milestone-${milestone.key}`}
                        data-milestone-state={milestone.state}
                      >
                        <span className="cp-timeline-node cp-num" aria-hidden="true">
                          {milestone.state === "completed" ? (
                            <SfIcon name="checkCircle" size={16} />
                          ) : milestone.state === "cancelled" ? (
                            <SfIcon name="close" size={15} />
                          ) : (
                            index + 1
                          )}
                        </span>
                        <div className="cp-timeline-content">
                          <div className="cp-timeline-head">
                            <h2 className="cp-timeline-title">{info.label}</h2>
                            {milestone.occurredAt && (
                              <time
                                className="cp-timeline-time cp-num"
                                dateTime={milestone.occurredAt}
                              >
                                {formatDateTimeVi(milestone.occurredAt)}
                              </time>
                            )}
                          </div>
                          <p className="cp-timeline-desc">{info.timelineDesc}</p>
                        </div>
                      </li>
                    );
                  })}
                </ol>
              </div>
            </section>
          )}

          {/* ==============================================================
              SECTION 4: MY ALBUMS
             ============================================================== */}
          {activeTab === "albums" && (
            <section className="cp-section-stack" data-testid="journey-albums-section">
              <div className="cp-page-head">
                <h1 className="cp-page-title">Bộ ảnh của bạn</h1>
                <p className="cp-page-lead">
                  Chỉ những bộ ảnh được gắn trực tiếp với lịch hẹn này và đã được studio mở chia sẻ mới hiển thị tại đây.
                </p>
              </div>

              {overview.albums.length > 0 ? (
                <div
                  className={`cp-album-grid ${overview.albums.length === 1 ? "cp-album-grid--single" : ""}`}
                >
                  {overview.albums.map((alb) => (
                    <article
                      key={alb.albumId}
                      className="cp-album-card"
                      data-testid={`journey-album-card-${alb.albumId}`}
                    >
                      <div className="cp-album-cover-wrap">
                        {alb.coverThumbnailUrl ? (
                          <img
                            src={`${apiBase}${alb.coverThumbnailUrl}`}
                            alt={`Ảnh bìa ${alb.title}`}
                            width={480}
                            height={360}
                            loading="lazy"
                            crossOrigin="use-credentials"
                            referrerPolicy="no-referrer"
                            className="cp-album-cover-img"
                          />
                        ) : (
                          <div className="cp-album-cover-placeholder" aria-hidden="true">
                            <SfIcon name="camera" size={32} />
                          </div>
                        )}
                      </div>
                      <div className="cp-album-body">
                        <div>
                          <span
                            className={`cp-badge cp-badge--${alb.accessState === "delivered" ? "delivered" : "ready"}`}
                          >
                            <span className="cp-badge-dot" aria-hidden="true" />
                            {alb.accessState === "delivered"
                              ? "Đã bàn giao"
                              : "Sẵn sàng xem & chọn ảnh"}
                          </span>
                        </div>
                        <h2 className="cp-album-title">{alb.title}</h2>
                        {alb.description && <p className="cp-album-desc">{alb.description}</p>}
                        <div className="cp-album-stats cp-num">
                          <span>{alb.photoCount} ảnh</span>
                          <span>{alb.favoriteCount} ảnh yêu thích</span>
                          <span>
                            {alb.allowDownload ? "Cho phép tải ảnh" : "Chế độ xem trước"}
                          </span>
                        </div>
                        <div className="cp-album-footer">
                          <button
                            type="button"
                            className="cp-btn cp-btn-primary"
                            style={{ width: "100%" }}
                            data-testid="journey-open-album-btn"
                            disabled={openingAlbumId === alb.albumId}
                            onClick={() => void handleOpenAlbum(alb.albumId)}
                          >
                            {openingAlbumId === alb.albumId
                              ? "Đang mở thư viện ảnh…"
                              : "Mở bộ ảnh của bạn"}
                          </button>
                        </div>
                      </div>
                    </article>
                  ))}
                </div>
              ) : (
                <div
                  className="cp-empty-state"
                  data-testid="journey-album-empty"
                  data-availability={overview.albumAvailability}
                >
                  <div className="cp-empty-icon" aria-hidden="true">
                    <SfIcon
                      name={overview.albumAvailability === "access_revoked" ? "lock" : "camera"}
                      size={24}
                    />
                  </div>
                  <h2 className="cp-empty-title">
                    {overview.albumAvailability === "preparing"
                      ? "Bộ ảnh đang trong quá trình hậu kỳ"
                      : overview.albumAvailability === "access_revoked"
                        ? "Quyền truy cập thư viện ảnh đang đóng"
                        : "Bộ ảnh chưa sẵn sàng"}
                  </h2>
                  <p className="cp-empty-desc">
                    {overview.albumAvailability === "preparing"
                      ? "Đội ngũ chỉnh sửa đang hoàn thiện bộ ảnh của bạn. Ngay khi album được xuất bản và cấp quyền xem, nút mở thư viện ảnh sẽ tự động hiển thị tại đây."
                      : overview.albumAvailability === "access_revoked"
                        ? "Liên kết xem album hiện đã hết hạn hoặc được studio thu hồi. Vui lòng liên hệ studio nếu bạn cần mở lại quyền truy cập."
                        : "Sau khi buổi chụp hoàn thành và studio xuất bản album chính thức, bộ ảnh của bạn sẽ xuất hiện ngay tại mục này."}
                  </p>
                  <button
                    type="button"
                    className="cp-btn cp-btn-secondary"
                    onClick={() => selectTab("contact")}
                  >
                    Liên hệ studio
                  </button>
                </div>
              )}
            </section>
          )}

          {/* ==============================================================
              SECTION 5: CONTACT STUDIO
             ============================================================== */}
          {activeTab === "contact" && (
            <section className="cp-section-stack" data-testid="journey-contact-section">
              <div className="cp-page-head">
                <h1 className="cp-page-title">Liên hệ {overview.studio.displayName}</h1>
                <p className="cp-page-lead">
                  Nếu bạn cần trao đổi thêm về lịch chụp, trang phục hoặc quyền xem bộ ảnh, vui lòng kết nối qua các kênh chính thức dưới đây.
                </p>
              </div>

              <div className="cp-panel">
                <div className="cp-contact-grid">
                  {overview.studio.phone && (
                    <a
                      href={`tel:${overview.studio.phone.replace(/\s+/g, "")}`}
                      className="cp-contact-item"
                    >
                      <span className="cp-contact-item-label">Điện thoại / Hotline</span>
                      <span className="cp-contact-item-value cp-num">
                        {overview.studio.phone}
                      </span>
                    </a>
                  )}
                  {overview.studio.email && (
                    <a href={`mailto:${overview.studio.email}`} className="cp-contact-item">
                      <span className="cp-contact-item-label">Email liên hệ</span>
                      <span className="cp-contact-item-value">{overview.studio.email}</span>
                    </a>
                  )}
                  {overview.studio.businessAddress && (
                    <div className="cp-contact-item">
                      <span className="cp-contact-item-label">Địa chỉ studio</span>
                      <span className="cp-contact-item-value">
                        {overview.studio.businessAddress}
                      </span>
                    </div>
                  )}
                  {overview.studio.openingHours && (
                    <div className="cp-contact-item">
                      <span className="cp-contact-item-label">Giờ mở cửa</span>
                      <span className="cp-contact-item-value cp-num">
                        {overview.studio.openingHours}
                      </span>
                    </div>
                  )}
                </div>

                {!overview.studio.phone &&
                  !overview.studio.email &&
                  !overview.studio.businessAddress && (
                    <p style={{ margin: 0, color: "var(--cp-muted)" }}>
                      Studio chưa công khai thông tin liên hệ trên website. Vui lòng phản hồi qua kênh bạn đã trao đổi ban đầu với studio.
                    </p>
                  )}

                {(socialEntries.length > 0 || overview.studio.publicSlug) && (
                  <div className="cp-social-row">
                    {overview.studio.publicSlug && (
                      <a
                        href={`/s/${overview.studio.publicSlug}`}
                        className="cp-btn cp-btn-secondary"
                      >
                        Xem trang giới thiệu studio
                      </a>
                    )}
                    {socialEntries.map(([key, url]) => (
                      <a
                        key={key}
                        href={url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="cp-btn cp-btn-secondary"
                      >
                        {SOCIAL_LABELS[key] ?? key}
                      </a>
                    ))}
                  </div>
                )}

                <div className="cp-policy-note">
                  Cần thay đổi ngày giờ chụp hoặc hủy lịch hẹn? Vui lòng liên hệ trực tiếp với studio để đội ngũ hỗ trợ kiểm tra lịch phòng và xác nhận lại cho bạn.
                </div>
              </div>
            </section>
          )}
        </div>
      </main>

      <footer className="cp-footer">
        <div className="cp-container cp-footer-inner">
          <span translate="no">{overview.studio.displayName}</span>
          <span className="cp-num">
            Liên kết riêng tư có hiệu lực đến{" "}
            {formatDateTimeVi(overview.expiresAt)}
          </span>
        </div>
      </footer>

      {/* Mobile Bottom Navigation (Safe-area aware, >=48px touch targets) */}
      <nav className="cp-nav-mobile" aria-label="Điều hướng di động">
        {NAV_ITEMS.map((item) => (
          <button
            key={item.id}
            type="button"
            className="cp-nav-mobile-btn"
            data-testid={`journey-mobile-nav-${item.id}`}
            aria-current={activeTab === item.id ? "page" : undefined}
            onClick={() => selectTab(item.id)}
          >
            <SfIcon name={item.icon} size={18} />
            <span>{item.mobileLabel}</span>
          </button>
        ))}
      </nav>
    </div>
  );
}

function SessionCard({
  session,
  totalSessions,
}: {
  session: JourneySessionDTO;
  totalSessions: number;
}) {
  const { month, day } = formatDateBadgeParts(session.startsAt, session.timezone);
  const statusMeta = SESSION_STATUS_LABELS[session.status];

  return (
    <article
      className={`cp-session-card ${session.status === "cancelled" ? "cp-session-card--cancelled" : ""}`}
      data-testid={`journey-session-${session.sessionSequence}`}
    >
      <div className="cp-date-block cp-num" aria-hidden="true">
        <span className="cp-date-month">{month}</span>
        <span className="cp-date-day">{day}</span>
      </div>
      <div className="cp-session-body">
        <div className="cp-session-top">
          <h3 className="cp-session-heading">
            {totalSessions > 1 ? `Buổi chụp ${session.sessionSequence}` : "Buổi chụp chính"}
          </h3>
          <div className="cp-session-badges">
            <span className={`cp-badge cp-badge--${statusMeta.tone}`}>
              <span className="cp-badge-dot" aria-hidden="true" />
              {statusMeta.label}
            </span>
            {session.wasRescheduled && (
              <span className="cp-badge cp-badge--rescheduled">Đã cập nhật lịch</span>
            )}
          </div>
        </div>
        <ul className="cp-meta-list">
          <li className="cp-meta-item cp-num">
            <SfIcon name="clock" size={16} />
            <span>
              {formatTimeRangeVi(session.startsAt, session.endsAt, session.timezone)} (
              {formatTimezoneLabel(session.timezone)})
            </span>
          </li>
          {(session.locationName || session.locationAddress) && (
            <li className="cp-meta-item">
              <SfIcon name="today" size={16} />
              <span>
                {session.locationName}
                {session.locationAddress ? ` — ${session.locationAddress}` : ""}
              </span>
            </li>
          )}
        </ul>
      </div>
    </article>
  );
}
