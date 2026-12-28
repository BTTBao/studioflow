import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
} from "react";
import {
  fetchPublicStudioSite,
  resolvePublicApiUrl,
  type PublicPortfolioItemDTO,
  type PublicServicePackageDTO,
  type PublicStudioSiteDTO,
} from "../../api/client";
import "../../styles/public-site.css";
import { PublicBookingInquiryForm } from "./PublicBookingInquiryForm";
import {
  PublicCostumeCatalogSection,
  PublicCostumeDetailSection,
  PublicRentalInquirySection,
} from "./PublicCostumeExperience";

export type PublicPageSection =
  | { kind: "home" }
  | { kind: "about" }
  | { kind: "portfolio" }
  | { kind: "services" }
  | { kind: "service_detail"; serviceSlug: string }
  | { kind: "costumes" }
  | { kind: "costume_detail"; costumeSlug: string }
  | { kind: "rent"; costumeSlug?: string | null; sizeLabel?: string | null }
  | { kind: "book"; serviceSlug?: string | null }
  | { kind: "contact" };

const CATEGORY_LABELS: Record<string, string> = {
  wedding: "Ảnh cưới",
  wedding_studio: "Ảnh cưới Studio",
  bridal_portrait: "Chân dung cô dâu",
  pre_wedding: "Pre-Wedding",
  family: "Gia đình",
  portrait: "Chân dung",
  editorial: "Editorial",
  lookbook: "Lookbook",
  commercial: "Thương mại",
  studio: "Không gian Studio",
  other: "Khác",
};

const SOCIAL_LABELS: Record<string, string> = {
  facebook: "Facebook",
  instagram: "Instagram",
  tiktok: "TikTok",
  zalo: "Zalo",
  website: "Website",
  maps: "Chỉ đường Google Maps",
  customerPortalUrl: "Cổng nhận ảnh khách hàng",
};

function formatCategory(raw: string | null): string {
  if (!raw) return "";
  return CATEGORY_LABELS[raw.toLowerCase()] ?? raw;
}

function formatVnd(amount: number): string {
  return `${new Intl.NumberFormat("vi-VN").format(amount)} ₫`;
}

function formatDuration(minutes: number): string {
  if (minutes < 60) return `${minutes} phút`;
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  return m > 0 ? `${h} giờ ${m} phút` : `${h} giờ`;
}

function parsePublicSubpath(pathname: string, slug: string): PublicPageSection {
  const prefix = `/s/${slug}`;
  let rest = pathname.startsWith(prefix) ? pathname.slice(prefix.length) : "";
  rest = rest.replace(/^\/+|\/+$/g, "");
  if (!rest) return { kind: "home" };
  if (rest === "about") return { kind: "about" };
  if (rest === "portfolio") return { kind: "portfolio" };
  if (rest === "services") return { kind: "services" };
  if (rest === "costumes") return { kind: "costumes" };
  if (rest === "rent") {
    const params = new URLSearchParams(window.location.search);
    return {
      kind: "rent",
      costumeSlug: params.get("costume"),
      sizeLabel: params.get("size"),
    };
  }
  if (rest === "contact") return { kind: "contact" };
  if (rest === "book") {
    const params = new URLSearchParams(window.location.search);
    return { kind: "book", serviceSlug: params.get("service") };
  }
  if (rest.startsWith("services/")) {
    const svcSlug = decodeURIComponent(rest.slice("services/".length).split("/")[0] || "");
    if (svcSlug) return { kind: "service_detail", serviceSlug: svcSlug };
  }
  if (rest.startsWith("costumes/")) {
    const cSlug = decodeURIComponent(rest.slice("costumes/".length).split("/")[0] || "");
    if (cSlug) return { kind: "costume_detail", costumeSlug: cSlug };
  }
  return { kind: "home" };
}

function buildPublicPath(slug: string, section: PublicPageSection): string {
  switch (section.kind) {
    case "home":
      return `/s/${slug}`;
    case "about":
      return `/s/${slug}/about`;
    case "portfolio":
      return `/s/${slug}/portfolio`;
    case "services":
      return `/s/${slug}/services`;
    case "service_detail":
      return `/s/${slug}/services/${encodeURIComponent(section.serviceSlug)}`;
    case "costumes":
      return `/s/${slug}/costumes`;
    case "costume_detail":
      return `/s/${slug}/costumes/${encodeURIComponent(section.costumeSlug)}`;
    case "rent": {
      const sp = new URLSearchParams();
      if (section.costumeSlug) sp.set("costume", section.costumeSlug);
      if (section.sizeLabel) sp.set("size", section.sizeLabel);
      const q = sp.toString();
      return q ? `/s/${slug}/rent?${q}` : `/s/${slug}/rent`;
    }
    case "book":
      return section.serviceSlug
        ? `/s/${slug}/book?service=${encodeURIComponent(section.serviceSlug)}`
        : `/s/${slug}/book`;
    case "contact":
      return `/s/${slug}/contact`;
  }
}

interface PublicStudioRendererProps {
  site: PublicStudioSiteDTO;
  section: PublicPageSection;
  onNavigate: (next: PublicPageSection) => void;
  /** Optional map of private asset URL -> object blob URL used only in owner preview mode */
  previewBlobUrls?: Record<string, string>;
  onClosePreview?: () => void;
}

export function PublicStudioRenderer({
  site,
  section,
  onNavigate,
  previewBlobUrls,
  onClosePreview,
}: PublicStudioRendererProps) {
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [selectedCategory, setSelectedCategory] = useState<string>("all");
  const [lightboxIndex, setLightboxIndex] = useState<number | null>(null);
  const lightboxTriggerRef = useRef<HTMLButtonElement | null>(null);
  const lightboxCloseBtnRef = useRef<HTMLButtonElement | null>(null);

  const resolveMedia = useCallback(
    (url: string | null): string | null => {
      if (!url) return null;
      if (previewBlobUrls && previewBlobUrls[url]) {
        return previewBlobUrls[url];
      }
      return resolvePublicApiUrl(url);
    },
    [previewBlobUrls],
  );

  // Sync document title, description, and noindex robots tag for previews
  useEffect(() => {
    const prevTitle = document.title;
    const sectionTitles: Record<PublicPageSection["kind"], string> = {
      home: site.tagline ? `${site.displayName} — ${site.tagline}` : site.displayName,
      about: `Giới thiệu — ${site.displayName}`,
      portfolio: `Bộ sưu tập — ${site.displayName}`,
      services: `Gói chụp — ${site.displayName}`,
      service_detail: `Chi tiết gói chụp — ${site.displayName}`,
      costumes: `Trang phục cho thuê — ${site.displayName}`,
      costume_detail: `Chi tiết trang phục — ${site.displayName}`,
      rent: `Gửi yêu cầu thuê trang phục — ${site.displayName}`,
      book: `Gửi yêu cầu đặt lịch — ${site.displayName}`,
      contact: `Liên hệ — ${site.displayName}`,
    };
    document.title = site.isPreview
      ? `[Bản xem trước] ${sectionTitles[section.kind]}`
      : sectionTitles[section.kind];

    let metaDesc = document.querySelector<HTMLMetaElement>('meta[name="description"]');
    if (!metaDesc) {
      metaDesc = document.createElement("meta");
      metaDesc.name = "description";
      document.head.appendChild(metaDesc);
    }
    metaDesc.content = site.description || site.tagline || site.displayName;

    let robotsMeta = document.querySelector<HTMLMetaElement>('meta[name="robots"]');
    if (site.isPreview) {
      if (!robotsMeta) {
        robotsMeta = document.createElement("meta");
        robotsMeta.name = "robots";
        document.head.appendChild(robotsMeta);
      }
      robotsMeta.content = "noindex, nofollow, noarchive";
    } else if (robotsMeta) {
      robotsMeta.remove();
    }

    return () => {
      document.title = prevTitle;
    };
  }, [section.kind, site.description, site.displayName, site.isPreview, site.tagline]);

  const categories = useMemo(() => {
    const set = new Set<string>();
    for (const item of site.portfolio) {
      if (item.category) set.add(item.category);
    }
    return Array.from(set);
  }, [site.portfolio]);

  const filteredPortfolio = useMemo(() => {
    if (selectedCategory === "all") return site.portfolio;
    return site.portfolio.filter((p) => p.category === selectedCategory);
  }, [selectedCategory, site.portfolio]);

  const closeLightbox = useCallback(() => {
    setLightboxIndex(null);
    window.requestAnimationFrame(() => {
      lightboxTriggerRef.current?.focus();
    });
  }, []);

  useEffect(() => {
    if (lightboxIndex === null) return;
    lightboxCloseBtnRef.current?.focus();
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") {
        e.preventDefault();
        closeLightbox();
      } else if (e.key === "ArrowRight") {
        e.preventDefault();
        setLightboxIndex((idx) =>
          idx === null ? null : (idx + 1) % Math.max(1, filteredPortfolio.length),
        );
      } else if (e.key === "ArrowLeft") {
        e.preventDefault();
        setLightboxIndex((idx) =>
          idx === null
            ? null
            : (idx - 1 + filteredPortfolio.length) % Math.max(1, filteredPortfolio.length),
        );
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [closeLightbox, filteredPortfolio.length, lightboxIndex]);

  const brandingVars = useMemo(
    () =>
      ({
        "--ps-primary": site.branding.primaryColor,
        "--ps-primary-fg": site.branding.primaryForegroundColor,
        "--ps-accent": site.branding.accentColor,
        "--ps-accent-fg": site.branding.accentForegroundColor,
        "--ps-surface": site.branding.surfaceColor,
      }) as CSSProperties,
    [site.branding],
  );

  const heroSrc =
    resolveMedia(site.heroImageUrl) ??
    (site.portfolio[0] ? resolveMedia(site.portfolio[0].imageUrl) : null);

  const navigateAndClose = (next: PublicPageSection) => {
    setMobileMenuOpen(false);
    onNavigate(next);
    if (!site.isPreview) {
      window.scrollTo({ top: 0, behavior: "smooth" });
    }
  };

  const openLightbox = (item: PublicPortfolioItemDTO, trigger: HTMLButtonElement) => {
    const idx = filteredPortfolio.findIndex((p) => p.id === item.id);
    if (idx < 0) return;
    lightboxTriggerRef.current = trigger;
    setLightboxIndex(idx);
  };

  const activeLightboxItem =
    lightboxIndex !== null ? filteredPortfolio[lightboxIndex] ?? null : null;

  const selectedService: PublicServicePackageDTO | null =
    section.kind === "service_detail"
      ? site.services.find((s) => s.slug === section.serviceSlug) ?? null
      : null;

  const studioInitial = (site.displayName.trim()[0] || "S").toUpperCase();
  const externalSocialEntries = Object.entries(site.contact.socialLinks || {}).filter(
    ([k, v]) => k !== "customerPortalUrl" && Boolean(v),
  );
  const customerPortalUrl = site.contact.socialLinks?.customerPortalUrl || null;

  const navItems: Array<{
    kind: "home" | "about" | "portfolio" | "services" | "costumes" | "contact";
    label: string;
  }> = [
    { kind: "home", label: "Trang chủ" },
    { kind: "about", label: "Giới thiệu" },
    { kind: "portfolio", label: "Bộ sưu tập" },
    { kind: "services", label: "Gói chụp" },
    ...(site.hasPublicCostumes ? [{ kind: "costumes" as const, label: "Trang phục" }] : []),
    { kind: "contact", label: "Liên hệ" },
  ];

  const isNavActive = (kind: string) =>
    section.kind === kind ||
    (kind === "services" && section.kind === "service_detail") ||
    (kind === "costumes" &&
      (section.kind === "costume_detail" || section.kind === "rent"));

  const renderPortfolioGrid = (items: PublicPortfolioItemDTO[]) => {
    if (items.length === 0) {
      return (
        <div className="ps-empty" data-testid="public-portfolio-empty">
          Studio đang cập nhật bộ sưu tập ảnh mới. Vui lòng quay lại sau.
        </div>
      );
    }
    return (
      <div className="ps-gallery-grid" data-testid="public-portfolio-grid">
        {items.map((item) => {
          const thumbSrc = resolveMedia(item.thumbnailUrl) ?? resolveMedia(item.imageUrl);
          return (
            <figure key={item.id} className="ps-gallery-item" data-testid={`public-photo-${item.id}`}>
              <button
                type="button"
                className="ps-gallery-btn"
                aria-label={`Xem lớn ảnh: ${item.title || item.altText}`}
                onClick={(e) => openLightbox(item, e.currentTarget)}
              >
                {thumbSrc && <img src={thumbSrc} alt={item.altText} loading="lazy" />}
              </button>
              {(item.title || item.category) && (
                <figcaption className="ps-gallery-caption">
                  {item.title && <span className="ps-gallery-title">{item.title}</span>}
                  {item.category && (
                    <span className="ps-gallery-meta">{formatCategory(item.category)}</span>
                  )}
                </figcaption>
              )}
            </figure>
          );
        })}
      </div>
    );
  };

  const renderServiceCards = (items: PublicServicePackageDTO[]) => {
    if (items.length === 0) {
      return (
        <div className="ps-empty" data-testid="public-services-empty">
          Thông tin các gói chụp đang được cập nhật. Vui lòng liên hệ trực tiếp với studio để được tư vấn.
        </div>
      );
    }
    return (
      <div className="ps-services-grid" data-testid="public-services-grid">
        {items.map((svc) => {
          const coverSrc = resolveMedia(svc.imageUrl);
          return (
            <article
              key={svc.slug}
              className="ps-service-card"
              data-testid={`public-service-card-${svc.slug}`}
            >
              {coverSrc && (
                <div className="ps-service-media">
                  <img src={coverSrc} alt={svc.name} loading="lazy" />
                </div>
              )}
              <div className="ps-service-body">
                <div className="ps-service-top">
                  <h3 className="ps-service-name">{svc.name}</h3>
                  {svc.referencePriceVnd !== null ? (
                    <span className="ps-service-price" data-testid={`public-service-price-${svc.slug}`}>
                      Từ {formatVnd(svc.referencePriceVnd)}
                    </span>
                  ) : (
                    <span className="ps-service-price-muted" data-testid={`public-service-price-${svc.slug}`}>
                      Liên hệ báo giá
                    </span>
                  )}
                </div>
                {svc.description && <p className="ps-service-desc">{svc.description}</p>}
                <ul className="ps-service-facts">
                  <li>Thời lượng: {formatDuration(svc.estimatedDurationMinutes)}</li>
                  <li>{svc.deliverables.editedPhotosCount} ảnh chỉnh sửa</li>
                  {svc.deliverables.includesMakeup && <li>Đã gồm trang điểm</li>}
                  {svc.deliverables.includesCostumeRental && (
                    <li>
                      Trang phục ({svc.deliverables.costumeAllowanceCount || 1} bộ)
                    </li>
                  )}
                </ul>
                <div className="ps-service-actions" style={{ display: "flex", gap: "1.1rem", alignItems: "center", flexWrap: "wrap" }}>
                  <button
                    type="button"
                    className="ps-text-link"
                    data-testid={`public-service-detail-btn-${svc.slug}`}
                    onClick={() =>
                      navigateAndClose({ kind: "service_detail", serviceSlug: svc.slug })
                    }
                  >
                    Xem chi tiết gói chụp
                  </button>
                  <button
                    type="button"
                    className="ps-text-link"
                    data-testid={`public-service-inquire-btn-${svc.slug}`}
                    onClick={() =>
                      navigateAndClose({ kind: "book", serviceSlug: svc.slug })
                    }
                  >
                    Gửi yêu cầu đặt lịch
                  </button>
                </div>
              </div>
            </article>
          );
        })}
      </div>
    );
  };

  const renderContactSection = (standalone: boolean) => (
    <section
      className={`ps-section${standalone ? "" : " ps-section-alt"}`}
      data-testid="public-contact-section"
    >
      <div className="ps-container">
        <div className="ps-section-head">
          <div>
            <h2 className="ps-section-title">Liên hệ {site.displayName}</h2>
            <p className="ps-section-subtitle">
              Trao đổi trực tiếp với đội ngũ studio về lịch trống, ý tưởng chụp và báo giá chi tiết.
            </p>
          </div>
        </div>

        <div className="ps-contact-grid">
          <div className="ps-info-panel">
            {site.contact.phone && (
              <div className="ps-info-row">
                <span className="ps-info-label">Điện thoại / Hotline</span>
                <span className="ps-info-value">
                  <a href={`tel:${site.contact.phone.replace(/\s+/g, "")}`}>
                    {site.contact.phone}
                  </a>
                </span>
              </div>
            )}
            {site.contact.email && (
              <div className="ps-info-row">
                <span className="ps-info-label">Email</span>
                <span className="ps-info-value">
                  <a href={`mailto:${site.contact.email}`}>{site.contact.email}</a>
                </span>
              </div>
            )}
            {site.contact.businessAddress && (
              <div className="ps-info-row">
                <span className="ps-info-label">Địa chỉ studio</span>
                <span className="ps-info-value">{site.contact.businessAddress}</span>
              </div>
            )}
            {site.contact.openingHours && (
              <div className="ps-info-row">
                <span className="ps-info-label">Giờ mở cửa</span>
                <span className="ps-info-value">{site.contact.openingHours}</span>
              </div>
            )}
            {!site.contact.phone &&
              !site.contact.email &&
              !site.contact.businessAddress && (
                <p className="ps-section-subtitle" style={{ margin: 0 }}>
                  Thông tin liên hệ đang được studio cập nhật.
                </p>
              )}
          </div>

          <div className="ps-info-panel">
            <div className="ps-info-row">
              <span className="ps-info-label">Kênh kết nối chính thức</span>
              {externalSocialEntries.length > 0 ? (
                <div className="ps-social-row">
                  {externalSocialEntries.map(([key, url]) => (
                    <a
                      key={key}
                      href={url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="ps-social-link"
                    >
                      {SOCIAL_LABELS[key] ?? key}
                    </a>
                  ))}
                </div>
              ) : (
                <span className="ps-info-value" style={{ color: "var(--ps-muted)" }}>
                  Liên hệ qua số điện thoại hoặc email của studio.
                </span>
              )}
            </div>

            {customerPortalUrl && (
              <div className="ps-info-row" style={{ marginTop: "0.75rem" }}>
                <span className="ps-info-label">Dành cho khách hàng đã chụp</span>
                <div>
                  <a
                    href={customerPortalUrl}
                    target={customerPortalUrl.startsWith("http") ? "_blank" : undefined}
                    rel={customerPortalUrl.startsWith("http") ? "noopener noreferrer" : undefined}
                    className="ps-btn-outline"
                    data-testid="public-customer-portal-link"
                  >
                    Mở cổng nhận ảnh khách hàng
                  </a>
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
    </section>
  );

  return (
    <div className="ps-root" style={brandingVars} data-testid="public-studio-site">
      <a className="ps-skip-link" href="#ps-main-content">
        Chuyển đến nội dung chính
      </a>

      {site.isPreview && (
        <div className="ps-preview-ribbon" role="status" data-testid="public-preview-banner">
          <span>
            <strong>Chế độ xem trước bản nháp (không lập chỉ mục)</strong> — Những thay đổi nháp chỉ
            hiển thị tại đây cho đến khi bạn nhấn Xuất bản.
          </span>
          {onClosePreview && (
            <button type="button" className="ps-preview-close" onClick={onClosePreview}>
              Đóng xem trước
            </button>
          )}
        </div>
      )}

      <header className="ps-header">
        <div className="ps-container ps-header-inner">
          <button
            type="button"
            className="ps-brand"
            data-testid="public-brand-home"
            onClick={() => navigateAndClose({ kind: "home" })}
          >
            {site.branding.logoUrl ? (
              <img
                src={site.branding.logoUrl}
                alt={site.displayName}
                className="ps-brand-logo"
              />
            ) : (
              <span className="ps-brand-monogram" aria-hidden="true">
                {studioInitial}
              </span>
            )}
            <span className="ps-brand-name">{site.displayName}</span>
          </button>

          <nav className="ps-nav" aria-label="Điều hướng website studio">
            {navItems.map((item) => (
              <button
                key={item.kind}
                type="button"
                className="ps-nav-link"
                aria-current={isNavActive(item.kind) ? "page" : undefined}
                data-testid={`public-nav-${item.kind}`}
                onClick={() => navigateAndClose({ kind: item.kind })}
              >
                {item.label}
              </button>
            ))}
            <button
              type="button"
              className="ps-nav-cta"
              data-testid="public-nav-book-cta"
              onClick={() => navigateAndClose({ kind: "book" })}
            >
              Gửi yêu cầu đặt lịch
            </button>
          </nav>

          <button
            type="button"
            className="ps-menu-btn"
            aria-label={mobileMenuOpen ? "Đóng menu" : "Mở menu"}
            aria-expanded={mobileMenuOpen}
            data-testid="public-mobile-menu-btn"
            onClick={() => setMobileMenuOpen((v) => !v)}
          >
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
              {mobileMenuOpen ? (
                <path d="M6 6l12 12M18 6L6 18" strokeLinecap="round" />
              ) : (
                <path d="M4 7h16M4 12h16M4 17h16" strokeLinecap="round" />
              )}
            </svg>
          </button>
        </div>

        <nav
          className={`ps-mobile-nav${mobileMenuOpen ? " is-open" : ""}`}
          aria-label="Điều hướng di động"
          data-testid="public-mobile-nav"
        >
          {navItems.map((item) => (
            <button
              key={item.kind}
              type="button"
              className="ps-mobile-nav-link"
              aria-current={isNavActive(item.kind) ? "page" : undefined}
              onClick={() => navigateAndClose({ kind: item.kind })}
            >
              {item.label}
            </button>
          ))}
          <button
            type="button"
            className="ps-mobile-nav-link"
            aria-current={section.kind === "book" ? "page" : undefined}
            data-testid="public-mobile-nav-book"
            onClick={() => navigateAndClose({ kind: "book" })}
          >
            Gửi yêu cầu đặt lịch
          </button>
        </nav>
      </header>

      <main id="ps-main-content">
        {section.kind === "home" && (
          <>
            <section className="ps-hero" data-testid="public-hero-section">
              <div className="ps-container ps-hero-grid">
                <div className="ps-hero-copy">
                  <h1 className="ps-hero-title" data-testid="public-studio-title">
                    {site.displayName}
                  </h1>
                  {site.tagline && <p className="ps-hero-tagline">{site.tagline}</p>}
                  {site.description && <p className="ps-hero-desc">{site.description}</p>}
                  <div className="ps-hero-actions">
                    <button
                      type="button"
                      className="ps-btn-primary"
                      onClick={() => navigateAndClose({ kind: "portfolio" })}
                    >
                      Khám phá bộ sưu tập
                    </button>
                    <button
                      type="button"
                      className="ps-btn-outline"
                      onClick={() => navigateAndClose({ kind: "services" })}
                    >
                      Xem gói chụp
                    </button>
                    {site.hasPublicCostumes && (
                      <button
                        type="button"
                        className="ps-btn-outline"
                        data-testid="public-hero-costumes-btn"
                        onClick={() => navigateAndClose({ kind: "costumes" })}
                      >
                        Tủ trang phục ({site.publicCostumeCount})
                      </button>
                    )}
                  </div>
                </div>

                <div className="ps-hero-media">
                  {heroSrc ? (
                    <img
                      src={heroSrc}
                      alt={site.displayName}
                      className="ps-hero-img"
                      data-testid="public-hero-image"
                    />
                  ) : (
                    <div className="ps-hero-placeholder">
                      <span>{site.displayName}</span>
                    </div>
                  )}
                </div>
              </div>
            </section>

            {/* Featured Portfolio */}
            <section className="ps-section ps-section-alt">
              <div className="ps-container">
                <div className="ps-section-head">
                  <div>
                    <h2 className="ps-section-title">Bộ sưu tập tiêu biểu</h2>
                    <p className="ps-section-subtitle">
                      Những khung hình được tuyển chọn và thực hiện bởi {site.displayName}.
                    </p>
                  </div>
                  {site.portfolio.length > 0 && (
                    <button
                      type="button"
                      className="ps-text-link"
                      onClick={() => navigateAndClose({ kind: "portfolio" })}
                    >
                      Xem toàn bộ bộ sưu tập
                    </button>
                  )}
                </div>
                {renderPortfolioGrid(site.portfolio.slice(0, 6))}
              </div>
            </section>

            {/* Featured Services */}
            <section className="ps-section">
              <div className="ps-container">
                <div className="ps-section-head">
                  <div>
                    <h2 className="ps-section-title">Gói dịch vụ chụp ảnh</h2>
                    <p className="ps-section-subtitle">
                      Mỗi gói dịch vụ được thiết kế rõ ràng về thời lượng và sản phẩm bàn giao.
                    </p>
                  </div>
                  {site.services.length > 0 && (
                    <button
                      type="button"
                      className="ps-text-link"
                      onClick={() => navigateAndClose({ kind: "services" })}
                    >
                      Tất cả gói chụp
                    </button>
                  )}
                </div>
                {renderServiceCards(site.services.slice(0, 4))}
              </div>
            </section>

            {/* About Teaser */}
            {site.aboutStory && (
              <section className="ps-section ps-section-alt">
                <div className="ps-container ps-about-grid">
                  <div>
                    <h2 className="ps-section-title" style={{ marginBottom: "1.25rem" }}>
                      Về {site.displayName}
                    </h2>
                    <p className="ps-story-text">{site.aboutStory}</p>
                  </div>
                  <div className="ps-info-panel">
                    {site.contact.businessAddress && (
                      <div className="ps-info-row">
                        <span className="ps-info-label">Địa chỉ</span>
                        <span className="ps-info-value">{site.contact.businessAddress}</span>
                      </div>
                    )}
                    {site.contact.openingHours && (
                      <div className="ps-info-row">
                        <span className="ps-info-label">Giờ đón khách</span>
                        <span className="ps-info-value">{site.contact.openingHours}</span>
                      </div>
                    )}
                    <div>
                      <button
                        type="button"
                        className="ps-text-link"
                        onClick={() => navigateAndClose({ kind: "about" })}
                      >
                        Đọc thêm câu chuyện studio
                      </button>
                    </div>
                  </div>
                </div>
              </section>
            )}

            {renderContactSection(false)}
          </>
        )}

        {section.kind === "about" && (
          <section className="ps-section" style={{ borderTop: "none" }} data-testid="public-about-page">
            <div className="ps-container">
              <div className="ps-section-head">
                <div>
                  <h1 className="ps-section-title">Về {site.displayName}</h1>
                  {site.tagline && <p className="ps-hero-tagline" style={{ marginTop: "0.5rem" }}>{site.tagline}</p>}
                </div>
              </div>
              <div className="ps-about-grid">
                <div>
                  <p className="ps-story-text">
                    {site.aboutStory ||
                      site.description ||
                      `${site.displayName} mang đến trải nghiệm nhiếp ảnh tinh tế và tận tâm.`}
                  </p>
                </div>
                <div className="ps-info-panel">
                  {site.contact.businessAddress && (
                    <div className="ps-info-row">
                      <span className="ps-info-label">Không gian studio</span>
                      <span className="ps-info-value">{site.contact.businessAddress}</span>
                    </div>
                  )}
                  {site.contact.openingHours && (
                    <div className="ps-info-row">
                      <span className="ps-info-label">Thời gian hoạt động</span>
                      <span className="ps-info-value">{site.contact.openingHours}</span>
                    </div>
                  )}
                  {site.contact.phone && (
                    <div className="ps-info-row">
                      <span className="ps-info-label">Liên hệ</span>
                      <span className="ps-info-value">
                        <a href={`tel:${site.contact.phone.replace(/\s+/g, "")}`}>
                          {site.contact.phone}
                        </a>
                      </span>
                    </div>
                  )}
                </div>
              </div>
            </div>
          </section>
        )}

        {section.kind === "portfolio" && (
          <section className="ps-section" style={{ borderTop: "none" }} data-testid="public-portfolio-page">
            <div className="ps-container">
              <div className="ps-section-head">
                <div>
                  <h1 className="ps-section-title">Bộ sưu tập</h1>
                  <p className="ps-section-subtitle">
                    Chọn bất kỳ khung hình nào để xem kích thước đầy đủ.
                  </p>
                </div>
              </div>

              {categories.length > 1 && (
                <div className="ps-filter-row" role="group" aria-label="Lọc bộ sưu tập theo chủ đề">
                  <button
                    type="button"
                    className="ps-filter-pill"
                    aria-pressed={selectedCategory === "all"}
                    onClick={() => setSelectedCategory("all")}
                  >
                    Tất cả ({site.portfolio.length})
                  </button>
                  {categories.map((cat) => (
                    <button
                      key={cat}
                      type="button"
                      className="ps-filter-pill"
                      aria-pressed={selectedCategory === cat}
                      onClick={() => setSelectedCategory(cat)}
                    >
                      {formatCategory(cat)}
                    </button>
                  ))}
                </div>
              )}

              {renderPortfolioGrid(filteredPortfolio)}
            </div>
          </section>
        )}

        {section.kind === "services" && (
          <section className="ps-section" style={{ borderTop: "none" }} data-testid="public-services-page">
            <div className="ps-container">
              <div className="ps-section-head">
                <div>
                  <h1 className="ps-section-title">Gói dịch vụ chụp ảnh</h1>
                  <p className="ps-section-subtitle">
                    Thông tin công khai về thời lượng, sản phẩm bàn giao và mức giá tham khảo.
                  </p>
                </div>
              </div>
              {renderServiceCards(site.services)}
            </div>
          </section>
        )}

        {section.kind === "service_detail" && (
          <section className="ps-section" style={{ borderTop: "none" }} data-testid="public-service-detail-page">
            <div className="ps-container">
              <div style={{ marginBottom: "1.75rem" }}>
                <button
                  type="button"
                  className="ps-text-link"
                  onClick={() => navigateAndClose({ kind: "services" })}
                >
                  Quay lại danh sách gói chụp
                </button>
              </div>

              {!selectedService ? (
                <div className="ps-empty">Không tìm thấy gói dịch vụ bạn yêu cầu.</div>
              ) : (
                <div className="ps-detail-layout">
                  <div className="ps-detail-image">
                    {resolveMedia(selectedService.imageUrl) || heroSrc ? (
                      <img
                        src={(resolveMedia(selectedService.imageUrl) || heroSrc) ?? ""}
                        alt={selectedService.name}
                      />
                    ) : (
                      <div className="ps-hero-placeholder">{selectedService.name}</div>
                    )}
                  </div>

                  <div style={{ display: "flex", flexDirection: "column", gap: "1.1rem" }}>
                    <span className="ps-gallery-meta">
                      {formatCategory(selectedService.category)}
                    </span>
                    <h1 className="ps-section-title" data-testid="public-service-detail-title">
                      {selectedService.name}
                    </h1>
                    {selectedService.referencePriceVnd !== null ? (
                      <div
                        className="ps-service-price"
                        style={{ fontSize: "1.25rem" }}
                        data-testid="public-service-detail-price"
                      >
                        Giá tham khảo: {formatVnd(selectedService.referencePriceVnd)}
                      </div>
                    ) : (
                      <div
                        className="ps-service-price-muted"
                        data-testid="public-service-detail-price"
                      >
                        Liên hệ studio để nhận báo giá phù hợp lịch chụp
                      </div>
                    )}

                    {selectedService.description && (
                      <p className="ps-story-text" style={{ color: "var(--ps-muted)" }}>
                        {selectedService.description}
                      </p>
                    )}

                    <div className="ps-info-panel">
                      <span className="ps-info-label">Bao gồm trong gói chụp</span>
                      <ul className="ps-deliverables-list">
                        <li>
                          Thời lượng dự kiến: {formatDuration(selectedService.estimatedDurationMinutes)}{" "}
                          ({selectedService.sessionsCount} buổi chụp)
                        </li>
                        <li>
                          {selectedService.deliverables.editedPhotosCount} ảnh chỉnh sửa hoàn thiện
                          {selectedService.deliverables.deliveredPhotosCount > 0
                            ? ` · ${selectedService.deliverables.deliveredPhotosCount} ảnh bàn giao`
                            : ""}
                        </li>
                        {selectedService.deliverables.includesMakeup && (
                          <li>Bao gồm trang điểm & làm tóc theo concept</li>
                        )}
                        {selectedService.deliverables.includesCostumeRental && (
                          <li>
                            Bao gồm trang phục chụp ({selectedService.deliverables.costumeAllowanceCount}{" "}
                            bộ)
                          </li>
                        )}
                        {selectedService.deliverables.highlights.map((hl, idx) => (
                          <li key={idx}>{hl}</li>
                        ))}
                      </ul>
                    </div>

                    <div style={{ display: "flex", flexWrap: "wrap", gap: "0.75rem", paddingTop: "0.5rem" }}>
                      <button
                        type="button"
                        className="ps-btn-primary"
                        data-testid="public-service-detail-inquire-btn"
                        onClick={() =>
                          navigateAndClose({ kind: "book", serviceSlug: selectedService.slug })
                        }
                      >
                        Gửi yêu cầu đặt lịch gói này
                      </button>
                      {site.contact.phone && (
                        <a
                          href={`tel:${site.contact.phone.replace(/\s+/g, "")}`}
                          className="ps-btn-outline"
                        >
                          Gọi tư vấn: {site.contact.phone}
                        </a>
                      )}
                    </div>
                  </div>
                </div>
              )}
            </div>
          </section>
        )}

        {section.kind === "book" && (
          <PublicBookingInquiryForm
            site={site}
            initialServiceSlug={section.serviceSlug}
            resolveMedia={resolveMedia}
            onBackToHome={() => navigateAndClose({ kind: "home" })}
          />
        )}

        {section.kind === "costumes" && (
          <PublicCostumeCatalogSection
            site={site}
            resolveMedia={(u) => resolveMedia(u ?? null)}
            onOpenDetail={(costumeSlug) =>
              navigateAndClose({ kind: "costume_detail", costumeSlug })
            }
            onStartInquiry={(costumeSlug, sizeLabel) =>
              navigateAndClose({ kind: "rent", costumeSlug, sizeLabel })
            }
          />
        )}

        {section.kind === "costume_detail" && (
          <PublicCostumeDetailSection
            site={site}
            costumeSlug={section.costumeSlug}
            resolveMedia={(u) => resolveMedia(u ?? null)}
            onBackToCatalog={() => navigateAndClose({ kind: "costumes" })}
            onStartInquiry={(costumeSlug, sizeLabel) =>
              navigateAndClose({ kind: "rent", costumeSlug, sizeLabel })
            }
          />
        )}

        {section.kind === "rent" && (
          <PublicRentalInquirySection
            site={site}
            initialCostumeSlug={section.costumeSlug}
            initialSizeLabel={section.sizeLabel}
            resolveMedia={(u) => resolveMedia(u ?? null)}
            onBackToCatalog={() => navigateAndClose({ kind: "costumes" })}
            onBackToHome={() => navigateAndClose({ kind: "home" })}
          />
        )}

        {section.kind === "contact" && renderContactSection(true)}
      </main>

      <footer className="ps-footer">
        <div className="ps-container ps-footer-inner">
          <span>
            © {new Date().getFullYear()} {site.displayName}
          </span>
          <span>Website vận hành bởi StudioFlow</span>
        </div>
      </footer>

      {activeLightboxItem && lightboxIndex !== null && (
        <div
          className="ps-lightbox-backdrop"
          role="dialog"
          aria-modal="true"
          aria-label={activeLightboxItem.title || activeLightboxItem.altText}
          data-testid="public-lightbox"
          onClick={(e) => {
            if (e.target === e.currentTarget) closeLightbox();
          }}
        >
          <div className="ps-lightbox-dialog">
            <div className="ps-lightbox-topbar">
              <span>
                {lightboxIndex + 1} / {filteredPortfolio.length}
              </span>
              <button
                ref={lightboxCloseBtnRef}
                type="button"
                className="ps-lightbox-btn"
                data-testid="public-lightbox-close"
                onClick={closeLightbox}
              >
                Đóng (Esc)
              </button>
            </div>
            <div className="ps-lightbox-stage">
              {filteredPortfolio.length > 1 && (
                <button
                  type="button"
                  className="ps-lightbox-btn"
                  aria-label="Ảnh trước"
                  onClick={() =>
                    setLightboxIndex(
                      (lightboxIndex - 1 + filteredPortfolio.length) % filteredPortfolio.length,
                    )
                  }
                >
                  Trước
                </button>
              )}
              <img
                src={resolveMedia(activeLightboxItem.imageUrl) ?? ""}
                alt={activeLightboxItem.altText}
                className="ps-lightbox-img"
              />
              {filteredPortfolio.length > 1 && (
                <button
                  type="button"
                  className="ps-lightbox-btn"
                  aria-label="Ảnh tiếp theo"
                  onClick={() =>
                    setLightboxIndex((lightboxIndex + 1) % filteredPortfolio.length)
                  }
                >
                  Sau
                </button>
              )}
            </div>
            {(activeLightboxItem.title || activeLightboxItem.caption) && (
              <div className="ps-lightbox-caption">
                {activeLightboxItem.title && <strong>{activeLightboxItem.title}</strong>}
                {activeLightboxItem.caption && <p>{activeLightboxItem.caption}</p>}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

interface PublicStudioSiteRouteProps {
  slug: string;
}

export default function PublicStudioSite({ slug }: PublicStudioSiteRouteProps) {
  const [site, setSite] = useState<PublicStudioSiteDTO | null>(null);
  const [loading, setLoading] = useState(true);
  const [notFound, setNotFound] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [section, setSection] = useState<PublicPageSection>(() =>
    parsePublicSubpath(window.location.pathname, slug),
  );

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setNotFound(false);
    setError(null);
    void fetchPublicStudioSite(slug, controller.signal)
      .then((data) => {
        if (controller.signal.aborted) return;
        if (!data) {
          setNotFound(true);
          setSite(null);
        } else {
          setSite(data);
        }
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === "AbortError") return;
        setError(err instanceof Error ? err.message : "Không thể tải website studio.");
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [slug]);

  useEffect(() => {
    const onPopState = () => {
      setSection(parsePublicSubpath(window.location.pathname, slug));
    };
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, [slug]);

  const handleNavigate = useCallback(
    (next: PublicPageSection) => {
      const targetPath = buildPublicPath(slug, next);
      if (window.location.pathname !== targetPath) {
        window.history.pushState({}, "", targetPath);
      }
      setSection(next);
    },
    [slug],
  );

  if (loading) {
    return (
      <div className="ps-root">
        <div className="ps-not-found" data-testid="public-studio-loading">
          <p>Đang tải không gian studio…</p>
        </div>
      </div>
    );
  }

  if (notFound || !site) {
    return (
      <div className="ps-root">
        <div className="ps-not-found" data-testid="public-studio-not-found">
          <h1>Không tìm thấy trang studio</h1>
          <p style={{ color: "var(--ps-muted)", maxWidth: "46ch", margin: 0 }}>
            {error ||
              "Địa chỉ studio này hiện chưa được xuất bản hoặc không tồn tại. Vui lòng kiểm tra lại đường dẫn."}
          </p>
        </div>
      </div>
    );
  }

  return <PublicStudioRenderer site={site} section={section} onNavigate={handleNavigate} />;
}
