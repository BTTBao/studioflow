import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent as ReactKeyboardEvent,
} from "react";
import {
  PublicInquirySubmitError,
  resolvePublicApiUrl,
  submitPublicBookingInquiry,
  type PublicBookingInquiryReceiptDTO,
  type PublicStudioSiteDTO,
} from "../../api/client";

interface PublicBookingInquiryFormProps {
  site: PublicStudioSiteDTO;
  initialServiceSlug?: string | null;
  resolveMedia?: (url: string | null) => string | null;
  onBackToHome: () => void;
}

const TIME_SLOT_OPTIONS: Array<{ value: string; title: string; detail: string }> = [
  { value: "Buổi sáng (09:00 - 12:00)", title: "Buổi sáng", detail: "09:00 – 12:00" },
  { value: "Buổi chiều (13:30 - 17:30)", title: "Buổi chiều", detail: "13:30 – 17:30" },
  { value: "Cuối ngày (17:30 - 20:00)", title: "Cuối ngày", detail: "17:30 – 20:00" },
  { value: "", title: "Linh hoạt", detail: "Studio tư vấn giờ" },
];

const FIELD_ANCHOR_ID: Record<string, string> = {
  preferredDate: "ps-inq-date",
  customerName: "ps-inq-name",
  customerPhone: "ps-inq-phone",
  customerEmail: "ps-inq-email",
  privacyConsent: "ps-inq-consent",
};

function getTodayVnYmd(): string {
  const fmt = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Ho_Chi_Minh",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  });
  return fmt.format(new Date());
}

function addDaysYmd(baseYmd: string, days: number): string {
  const [y, m, d] = baseYmd.split("-").map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d + days));
  const yy = dt.getUTCFullYear();
  const mm = String(dt.getUTCMonth() + 1).padStart(2, "0");
  const dd = String(dt.getUTCDate()).padStart(2, "0");
  return `${yy}-${mm}-${dd}`;
}

function makeIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return `pub-inq-${crypto.randomUUID()}`;
  }
  return `pub-inq-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

function formatVietnameseDate(ymd: string): string {
  const parts = ymd.split("-").map(Number);
  if (parts.length !== 3 || parts.some(Number.isNaN)) return ymd;
  const dt = new Date(Date.UTC(parts[0], parts[1] - 1, parts[2]));
  return new Intl.DateTimeFormat("vi-VN", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    timeZone: "UTC",
  }).format(dt);
}

function formatVnd(amount: number): string {
  return `${new Intl.NumberFormat("vi-VN").format(amount)}\u00A0₫`;
}

function formatDuration(minutes: number): string {
  if (minutes < 60) return `${minutes} phút`;
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  return m > 0 ? `${h} giờ ${m} phút` : `${h} giờ`;
}

export function PublicBookingInquiryForm({
  site,
  initialServiceSlug,
  resolveMedia,
  onBackToHome,
}: PublicBookingInquiryFormProps) {
  const resolveSrc = (url: string | null | undefined): string | null => {
    if (!url) return null;
    if (resolveMedia) return resolveMedia(url);
    return resolvePublicApiUrl(url);
  };

  const todayVn = useMemo(() => getTodayVnYmd(), []);
  const maxDateVn = useMemo(() => addDaysYmd(todayVn, 365), [todayVn]);
  const defaultDateVn = useMemo(() => addDaysYmd(todayVn, 7), [todayVn]);

  const validInitialSlug = useMemo(() => {
    if (!initialServiceSlug) return "";
    return site.services.some((s) => s.slug === initialServiceSlug) ? initialServiceSlug : "";
  }, [initialServiceSlug, site.services]);

  const [serviceSlug, setServiceSlug] = useState<string>(validInitialSlug);
  const [preferredDate, setPreferredDate] = useState<string>(defaultDateVn);
  const [preferredTimeSlot, setPreferredTimeSlot] = useState<string>("Buổi sáng (09:00 - 12:00)");
  const [customerName, setCustomerName] = useState<string>("");
  const [customerPhone, setCustomerPhone] = useState<string>("");
  const [customerEmail, setCustomerEmail] = useState<string>("");
  const [customerMessage, setCustomerMessage] = useState<string>("");
  const [privacyConsent, setPrivacyConsent] = useState<boolean>(false);
  const [honeypot, setHoneypot] = useState<string>("");

  const [idempotencyKey, setIdempotencyKey] = useState<string>(() => makeIdempotencyKey());
  const [submitting, setSubmitting] = useState<boolean>(false);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [touched, setTouched] = useState<Record<string, boolean>>({});
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [receipt, setReceipt] = useState<PublicBookingInquiryReceiptDTO | null>(null);
  const [copiedCode, setCopiedCode] = useState<boolean>(false);

  const errorSummaryRef = useRef<HTMLDivElement | null>(null);
  const receiptHeadingRef = useRef<HTMLHeadingElement | null>(null);

  const selectedService = useMemo(
    () => site.services.find((s) => s.slug === serviceSlug) ?? null,
    [serviceSlug, site.services],
  );

  // Authorized studio photography: selected service cover -> hero -> first portfolio photo
  const leadPhoto = useMemo(() => {
    if (selectedService?.imageUrl) {
      const src = resolveSrc(selectedService.imageUrl);
      if (src) {
        return {
          src,
          alt: selectedService.name,
          caption: selectedService.name,
        };
      }
    }
    const heroSrc = resolveSrc(site.heroImageUrl);
    if (heroSrc) {
      return {
        src: heroSrc,
        alt: site.displayName,
        caption: site.tagline || site.displayName,
      };
    }
    const firstPort = site.portfolio[0];
    if (firstPort) {
      const portSrc = resolveSrc(firstPort.imageUrl) ?? resolveSrc(firstPort.thumbnailUrl);
      if (portSrc) {
        return {
          src: portSrc,
          alt: firstPort.altText || site.displayName,
          caption: firstPort.title || site.tagline || site.displayName,
        };
      }
    }
    return null;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedService, site.heroImageUrl, site.portfolio, site.displayName, site.tagline]);

  // Up to 2 secondary authorized portfolio photographs distinct from the lead photo
  const secondaryPhotos = useMemo(() => {
    const assetKey = (url: string | null | undefined) =>
      (url ?? "").split("?")[0].replace(/\/(thumbnail|image)$/, "");
    const leadKey = assetKey(leadPhoto?.src);
    const picks: Array<{ id: string; src: string; alt: string }> = [];
    for (const item of site.portfolio) {
      const src = resolveSrc(item.thumbnailUrl) ?? resolveSrc(item.imageUrl);
      if (!src || assetKey(src) === leadKey) continue;
      picks.push({ id: item.id, src, alt: item.altText || item.title || site.displayName });
      if (picks.length >= 2) break;
    }
    return picks;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [leadPhoto?.src, site.portfolio, site.displayName]);

  const isDirty = Boolean(
    !receipt &&
      (customerName.trim() || customerPhone.trim() || customerEmail.trim() || customerMessage.trim()),
  );

  useEffect(() => {
    if (!isDirty) return;
    const onBeforeUnload = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = "";
    };
    window.addEventListener("beforeunload", onBeforeUnload);
    return () => window.removeEventListener("beforeunload", onBeforeUnload);
  }, [isDirty]);

  useEffect(() => {
    if (receipt) {
      window.scrollTo({ top: 0, behavior: "smooth" });
      window.requestAnimationFrame(() => {
        receiptHeadingRef.current?.focus();
      });
    }
  }, [receipt]);

  function validateField(name: string, nextVal?: string | boolean): string | null {
    switch (name) {
      case "customerName": {
        const v = (typeof nextVal === "string" ? nextVal : customerName).trim();
        return v.length < 2 ? "Nhập họ và tên của bạn (tối thiểu 2 ký tự)." : null;
      }
      case "customerPhone": {
        const raw = typeof nextVal === "string" ? nextVal : customerPhone;
        const digits = raw.replace(/[^0-9]/g, "");
        return digits.length < 7 || digits.length > 15
          ? "Nhập số điện thoại liên hệ hợp lệ (7–15 chữ số)."
          : null;
      }
      case "customerEmail": {
        const v = (typeof nextVal === "string" ? nextVal : customerEmail).trim();
        return v && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(v)
          ? "Kiểm tra lại định dạng email (ví dụ: tenban@email.com)."
          : null;
      }
      case "preferredDate": {
        const v = typeof nextVal === "string" ? nextVal : preferredDate;
        if (!v || v < todayVn) return "Chọn ngày chụp dự kiến từ hôm nay trở đi.";
        if (v > maxDateVn) return "Chọn ngày chụp trong vòng 12 tháng tới.";
        return null;
      }
      case "privacyConsent": {
        const v = typeof nextVal === "boolean" ? nextVal : privacyConsent;
        return !v ? "Đánh dấu đồng ý để studio có thể liên hệ tư vấn." : null;
      }
      default:
        return null;
    }
  }

  function validateAll(): Record<string, string> {
    const errs: Record<string, string> = {};
    for (const key of [
      "preferredDate",
      "customerName",
      "customerPhone",
      "customerEmail",
      "privacyConsent",
    ]) {
      const msg = validateField(key);
      if (msg) errs[key] = msg;
    }
    return errs;
  }

  function handleBlur(field: string) {
    setTouched((prev) => ({ ...prev, [field]: true }));
    const msg = validateField(field);
    setFieldErrors((prev) => {
      const next = { ...prev };
      if (msg) next[field] = msg;
      else delete next[field];
      return next;
    });
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (site.isPreview || submitting) return;

    const errs = validateAll();
    setFieldErrors(errs);
    setSubmitError(null);
    if (Object.keys(errs).length > 0) {
      window.requestAnimationFrame(() => {
        errorSummaryRef.current?.focus();
      });
      return;
    }

    setSubmitting(true);
    try {
      const res = await submitPublicBookingInquiry(
        site.slug,
        {
          serviceSlug: serviceSlug || null,
          customerName: customerName.trim(),
          customerPhone: customerPhone.trim(),
          customerEmail: customerEmail.trim() || null,
          preferredDate,
          preferredTimeSlot: preferredTimeSlot || null,
          customerMessage: customerMessage.trim() || null,
          privacyConsentAccepted: privacyConsent,
          website: honeypot || undefined,
        },
        idempotencyKey,
      );
      setReceipt(res);
    } catch (err) {
      if (err instanceof PublicInquirySubmitError) {
        if (err.code === "DUPLICATE_INQUIRY_SUBMISSION") {
          setSubmitError(
            "Bạn vừa gửi một yêu cầu tương tự gần đây. Studio đã ghi nhận yêu cầu trước đó và sẽ liên hệ lại với bạn.",
          );
        } else if (err.status === 429 || err.code === "RATE_LIMIT_EXCEEDED") {
          setSubmitError(
            "Bạn đã gửi quá nhiều yêu cầu trong thời gian ngắn. Vui lòng thử lại sau ít phút hoặc gọi trực tiếp cho studio.",
          );
        } else {
          setSubmitError(err.message);
        }
      } else {
        setSubmitError(
          "Không thể kết nối đến máy chủ. Hãy nhấn Gửi lại — hệ thống đảm bảo không tạo yêu cầu trùng lặp.",
        );
      }
    } finally {
      setSubmitting(false);
    }
  }

  function handleStartAnother() {
    setReceipt(null);
    setCopiedCode(false);
    setSubmitError(null);
    setFieldErrors({});
    setTouched({});
    setCustomerMessage("");
    setIdempotencyKey(makeIdempotencyKey());
  }

  async function handleCopyCode(code: string) {
    try {
      await navigator.clipboard.writeText(code);
      setCopiedCode(true);
      window.setTimeout(() => setCopiedCode(false), 2600);
    } catch {
      // Fallback selection copy
      const el = document.createElement("textarea");
      el.value = code;
      el.setAttribute("readonly", "");
      el.style.position = "absolute";
      el.style.left = "-9999px";
      document.body.appendChild(el);
      el.select();
      document.execCommand("copy");
      document.body.removeChild(el);
      setCopiedCode(true);
      window.setTimeout(() => setCopiedCode(false), 2600);
    }
  }

  // =========================================================================
  // B. Polished Editorial Inquiry Confirmation Experience
  // =========================================================================
  if (receipt) {
    return (
      <section
        className="ps-book-section ps-confirm-section"
        data-testid="public-inquiry-confirmation"
      >
        <div className="ps-container">
          <div className="ps-confirm-shell">
            {leadPhoto && (
              <div className="ps-confirm-banner">
                <img
                  src={leadPhoto.src}
                  alt={leadPhoto.alt}
                  width={960}
                  height={320}
                  decoding="async"
                  className="ps-confirm-banner-img"
                />
              </div>
            )}

            <div className="ps-confirm-body">
              <div className="ps-confirm-mark" aria-hidden="true">
                <svg
                  width="24"
                  height="24"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.8"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                >
                  <path d="M5 12.5l4.2 4.2L19 7" />
                </svg>
              </div>

              <h1
                ref={receiptHeadingRef}
                tabIndex={-1}
                className="ps-confirm-title"
              >
                Đã tiếp nhận yêu cầu đặt lịch
              </h1>

              <p className="ps-confirm-lead">
                Cảm ơn bạn đã gửi yêu cầu chụp ảnh cùng{" "}
                <strong translate="no">{receipt.studioDisplayName}</strong>.
              </p>

              <p className="ps-confirm-notice" data-testid="public-inquiry-disclaimer">
                {receipt.disclaimer}
              </p>

              <div className="ps-confirm-ref-bar">
                <div className="ps-confirm-ref-text">
                  <span className="ps-confirm-ref-label">Mã tham chiếu yêu cầu</span>
                  <span
                    className="ps-confirm-ref-code"
                    translate="no"
                    data-testid="public-inquiry-code"
                  >
                    {receipt.inquiryCode}
                  </span>
                </div>
                <button
                  type="button"
                  className="ps-copy-btn"
                  data-testid="public-inquiry-copy-code-btn"
                  onClick={() => void handleCopyCode(receipt.inquiryCode)}
                >
                  {copiedCode ? (
                    <>
                      <svg
                        width="15"
                        height="15"
                        viewBox="0 0 24 24"
                        fill="none"
                        stroke="currentColor"
                        strokeWidth="2"
                        aria-hidden="true"
                      >
                        <path d="M5 12.5l4.2 4.2L19 7" strokeLinecap="round" strokeLinejoin="round" />
                      </svg>
                      <span>Đã sao chép</span>
                    </>
                  ) : (
                    <>
                      <svg
                        width="15"
                        height="15"
                        viewBox="0 0 24 24"
                        fill="none"
                        stroke="currentColor"
                        strokeWidth="1.75"
                        aria-hidden="true"
                      >
                        <rect x="9" y="9" width="11" height="11" rx="2" />
                        <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1" />
                      </svg>
                      <span>Sao chép mã</span>
                    </>
                  )}
                </button>
                <span className="ps-sr-only" aria-live="polite">
                  {copiedCode ? `Đã sao chép mã ${receipt.inquiryCode}` : ""}
                </span>
              </div>

              <p className="ps-confirm-next-step">
                Lưu mã tham chiếu này để trao đổi thuận tiện khi studio liên hệ xác nhận lịch chụp.
              </p>

              <dl className="ps-confirm-summary">
                <div className="ps-confirm-row">
                  <dt>Studio tiếp nhận</dt>
                  <dd translate="no">{receipt.studioDisplayName}</dd>
                </div>
                <div className="ps-confirm-row">
                  <dt>Gói chụp quan tâm</dt>
                  <dd>{receipt.serviceName || "Tư vấn riêng — chưa chọn gói cụ thể"}</dd>
                </div>
                <div className="ps-confirm-row">
                  <dt>Thời gian dự kiến</dt>
                  <dd>
                    {formatVietnameseDate(receipt.preferredDate)}
                    {receipt.preferredTimeSlot ? ` · ${receipt.preferredTimeSlot}` : ""}
                  </dd>
                </div>
                {site.contact.openingHours && (
                  <div className="ps-confirm-row">
                    <dt>Giờ đón khách &amp; tư vấn</dt>
                    <dd>{site.contact.openingHours}</dd>
                  </div>
                )}
                {site.contact.phone && (
                  <div className="ps-confirm-row">
                    <dt>Liên hệ trực tiếp</dt>
                    <dd>
                      <a href={`tel:${site.contact.phone.replace(/\s+/g, "")}`}>
                        {site.contact.phone}
                      </a>
                    </dd>
                  </div>
                )}
              </dl>

              <div className="ps-confirm-actions">
                <button
                  type="button"
                  className="ps-btn-primary"
                  data-testid="public-inquiry-back-home-btn"
                  onClick={onBackToHome}
                >
                  Quay về trang chủ studio
                </button>
                <button
                  type="button"
                  className="ps-btn-outline"
                  onClick={handleStartAnother}
                >
                  Gửi yêu cầu khác
                </button>
              </div>
            </div>
          </div>
        </div>
      </section>
    );
  }

  function handleServiceRadioKeyDown(e: ReactKeyboardEvent<HTMLDivElement>) {
    const options = [...site.services.map((s) => s.slug), ""];
    const idx = options.indexOf(serviceSlug);
    if (e.key === "ArrowDown" || e.key === "ArrowRight") {
      e.preventDefault();
      setServiceSlug(options[(idx + 1 + options.length) % options.length]);
    } else if (e.key === "ArrowUp" || e.key === "ArrowLeft") {
      e.preventDefault();
      setServiceSlug(options[(idx - 1 + options.length) % options.length]);
    }
  }

  function handleSlotRadioKeyDown(e: ReactKeyboardEvent<HTMLDivElement>) {
    const options = TIME_SLOT_OPTIONS.map((o) => o.value);
    const idx = options.indexOf(preferredTimeSlot);
    if (e.key === "ArrowDown" || e.key === "ArrowRight") {
      e.preventDefault();
      setPreferredTimeSlot(options[(idx + 1 + options.length) % options.length]);
    } else if (e.key === "ArrowUp" || e.key === "ArrowLeft") {
      e.preventDefault();
      setPreferredTimeSlot(options[(idx - 1 + options.length) % options.length]);
    }
  }

  const errorEntries = Object.entries(fieldErrors);

  // =========================================================================
  // A. Luxury Editorial Photography Booking Page (Asymmetric Split)
  // =========================================================================
  return (
    <section className="ps-book-section" data-testid="public-inquiry-page">
      <div className="ps-container">
        <div className="ps-book-grid">
          {/* Left Column: Photography-Led Editorial Showcase */}
          <aside className="ps-book-visual" aria-label={`Không gian ảnh ${site.displayName}`}>
            {leadPhoto ? (
              <figure className="ps-book-lead-figure">
                <div className="ps-book-lead-frame">
                  <img
                    src={leadPhoto.src}
                    alt={leadPhoto.alt}
                    width={640}
                    height={800}
                    fetchPriority="high"
                    className="ps-book-lead-img"
                  />
                </div>
                {leadPhoto.caption && (
                  <figcaption className="ps-book-lead-caption">{leadPhoto.caption}</figcaption>
                )}
              </figure>
            ) : (
              <div className="ps-book-monogram-panel">
                <span className="ps-book-monogram-mark" aria-hidden="true">
                  {(site.displayName.trim()[0] || "S").toUpperCase()}
                </span>
                <span className="ps-book-monogram-name" translate="no">
                  {site.displayName}
                </span>
                {site.tagline && <p className="ps-book-monogram-tag">{site.tagline}</p>}
              </div>
            )}

            {secondaryPhotos.length > 0 && (
              <div
                className={`ps-book-diptych${secondaryPhotos.length === 1 ? " is-single" : ""}`}
                aria-label="Ảnh thực tế từ bộ sưu tập của studio"
              >
                {secondaryPhotos.map((photo) => (
                  <div key={photo.id} className="ps-book-diptych-frame">
                    <img
                      src={photo.src}
                      alt={photo.alt}
                      width={360}
                      height={270}
                      loading="lazy"
                      decoding="async"
                    />
                  </div>
                ))}
              </div>
            )}

            {(site.contact.businessAddress || site.contact.openingHours || site.contact.phone) && (
              <div className="ps-book-studio-coords">
                {site.contact.businessAddress && (
                  <div className="ps-book-coord">
                    <span className="ps-book-coord-label">Không gian studio</span>
                    <span className="ps-book-coord-value">{site.contact.businessAddress}</span>
                  </div>
                )}
                {site.contact.openingHours && (
                  <div className="ps-book-coord">
                    <span className="ps-book-coord-label">Giờ đón khách</span>
                    <span className="ps-book-coord-value">{site.contact.openingHours}</span>
                  </div>
                )}
                {site.contact.phone && (
                  <div className="ps-book-coord">
                    <span className="ps-book-coord-label">Trao đổi trực tiếp</span>
                    <span className="ps-book-coord-value">
                      <a href={`tel:${site.contact.phone.replace(/\s+/g, "")}`}>
                        {site.contact.phone}
                      </a>
                    </span>
                  </div>
                )}
              </div>
            )}
          </aside>

          {/* Right Column: Refined Editorial Inquiry Canvas */}
          <div className="ps-book-canvas">
            <header className="ps-book-header">
              <h1 className="ps-book-title">Đặt lịch tư vấn chụp ảnh</h1>
              <p className="ps-book-intro">
                Chia sẻ gói chụp và thời gian dự kiến — đội ngũ{" "}
                <span translate="no">{site.displayName}</span> sẽ kiểm tra lịch trống và liên hệ xác
                nhận trực tiếp cùng bạn.
              </p>
            </header>

            {submitError && (
              <div
                className="ps-alert-error"
                role="alert"
                data-testid="public-inquiry-error"
              >
                {submitError}
              </div>
            )}

            {errorEntries.length > 0 && (
              <div
                ref={errorSummaryRef}
                tabIndex={-1}
                role="alert"
                className="ps-error-summary"
                data-testid="public-inquiry-error-summary"
              >
                <p className="ps-error-summary-title">
                  Vui lòng hoàn thiện {errorEntries.length} mục trước khi gửi yêu cầu:
                </p>
                <ul>
                  {errorEntries.map(([key, msg]) => (
                    <li key={key}>
                      <a href={`#${FIELD_ANCHOR_ID[key] ?? "ps-inq-name"}`}>{msg}</a>
                    </li>
                  ))}
                </ul>
              </div>
            )}

            <form
              className="ps-book-form"
              onSubmit={(e) => void handleSubmit(e)}
              noValidate
              data-testid="public-inquiry-form"
            >
              {/* Hidden anti-spam honeypot */}
              <div className="ps-honeypot" aria-hidden="true">
                <label htmlFor="ps-inq-website">Website</label>
                <input
                  id="ps-inq-website"
                  type="text"
                  tabIndex={-1}
                  autoComplete="off"
                  value={honeypot}
                  onChange={(e) => setHoneypot(e.target.value)}
                />
              </div>

              {/* Synced native select for test/form compatibility (single keyboard stop via visual radiogroup below) */}
              <select
                id="ps-inq-service"
                name="serviceSlug"
                className="ps-sr-only"
                tabIndex={-1}
                aria-hidden="true"
                data-testid="public-inquiry-service-select"
                value={serviceSlug}
                onChange={(e) => setServiceSlug(e.target.value)}
              >
                <option value="">Tư vấn riêng / Chưa chọn gói cụ thể</option>
                {site.services.map((svc) => (
                  <option key={svc.slug} value={svc.slug}>
                    {svc.name}
                  </option>
                ))}
              </select>

              {/* Group 1: Visual Service Picker */}
              <fieldset className="ps-book-group">
                <legend className="ps-book-group-title">
                  Gói chụp quan tâm <span className="ps-opt-tag">(tùy chọn)</span>
                </legend>
                <div
                  className="ps-svc-picker"
                  role="radiogroup"
                  aria-label="Chọn gói chụp bạn quan tâm"
                  onKeyDown={handleServiceRadioKeyDown}
                >
                  {site.services.map((svc) => {
                    const checked = serviceSlug === svc.slug;
                    const thumbSrc = resolveSrc(svc.imageUrl);
                    return (
                      <button
                        key={svc.slug}
                        type="button"
                        role="radio"
                        aria-checked={checked}
                        data-testid={`public-inquiry-service-card-${svc.slug}`}
                        className={`ps-svc-option${checked ? " is-selected" : ""}`}
                        onClick={() => setServiceSlug(svc.slug)}
                      >
                        {thumbSrc ? (
                          <img
                            src={thumbSrc}
                            alt=""
                            aria-hidden="true"
                            width={64}
                            height={64}
                            loading="lazy"
                            decoding="async"
                            className="ps-svc-thumb"
                          />
                        ) : (
                          <span className="ps-svc-thumb-fallback" aria-hidden="true">
                            {(svc.name.trim()[0] || "G").toUpperCase()}
                          </span>
                        )}
                        <span className="ps-svc-info">
                          <span className="ps-svc-name">{svc.name}</span>
                          <span className="ps-svc-meta">
                            {formatDuration(svc.estimatedDurationMinutes)} ·{" "}
                            {svc.deliverables.editedPhotosCount} ảnh chỉnh sửa
                          </span>
                        </span>
                        <span className="ps-svc-right">
                          <span className="ps-svc-price">
                            {svc.referencePriceVnd !== null
                              ? formatVnd(svc.referencePriceVnd)
                              : "Liên hệ báo giá"}
                          </span>
                          <span className="ps-radio-dot" aria-hidden="true" />
                        </span>
                      </button>
                    );
                  })}

                  <button
                    type="button"
                    role="radio"
                    aria-checked={serviceSlug === ""}
                    data-testid="public-inquiry-service-card-custom"
                    className={`ps-svc-option is-compact${serviceSlug === "" ? " is-selected" : ""}`}
                    onClick={() => setServiceSlug("")}
                  >
                    <span className="ps-svc-info">
                      <span className="ps-svc-name">Tư vấn riêng — chưa chọn gói cụ thể</span>
                      <span className="ps-svc-meta">
                        Để studio gợi ý gói chụp phù hợp ý tưởng và ngân sách của bạn
                      </span>
                    </span>
                    <span className="ps-svc-right">
                      <span className="ps-radio-dot" aria-hidden="true" />
                    </span>
                  </button>
                </div>
              </fieldset>

              {/* Group 2: Preferred Date & Time */}
              <fieldset className="ps-book-group">
                <legend className="ps-book-group-title">Thời gian dự kiến</legend>
                <div className="ps-book-schedule-grid">
                  <div className="ps-field">
                    <label htmlFor="ps-inq-date">
                      Ngày chụp mong muốn <span className="ps-req" aria-hidden="true">*</span>
                    </label>
                    <input
                      id="ps-inq-date"
                      name="preferredDate"
                      type="date"
                      className="ps-input"
                      data-testid="public-inquiry-date-input"
                      min={todayVn}
                      max={maxDateVn}
                      value={preferredDate}
                      onChange={(e) => {
                        setPreferredDate(e.target.value);
                        if (touched.preferredDate) {
                          const msg = validateField("preferredDate", e.target.value);
                          setFieldErrors((prev) => {
                            const next = { ...prev };
                            if (msg) next.preferredDate = msg;
                            else delete next.preferredDate;
                            return next;
                          });
                        }
                      }}
                      onBlur={() => handleBlur("preferredDate")}
                      aria-invalid={Boolean(fieldErrors.preferredDate)}
                      aria-describedby={
                        fieldErrors.preferredDate ? "ps-inq-date-err" : "ps-inq-date-hint"
                      }
                      required
                    />
                    {fieldErrors.preferredDate ? (
                      <span id="ps-inq-date-err" className="ps-field-error">
                        {fieldErrors.preferredDate}
                      </span>
                    ) : (
                      <span id="ps-inq-date-hint" className="ps-field-hint">
                        Ngày dự kiến sẽ được studio kiểm tra và xác nhận lại.
                      </span>
                    )}
                  </div>

                  <div className="ps-field">
                    <span id="ps-inq-time-label" className="ps-field-label-text">
                      Khung giờ mong muốn <span className="ps-opt-tag">(tùy chọn)</span>
                    </span>
                    <div
                      className="ps-slot-grid"
                      role="radiogroup"
                      aria-labelledby="ps-inq-time-label"
                      data-testid="public-inquiry-time-select"
                      onKeyDown={handleSlotRadioKeyDown}
                    >
                      {TIME_SLOT_OPTIONS.map((opt) => {
                        const active = preferredTimeSlot === opt.value;
                        return (
                          <button
                            key={opt.value || "flexible"}
                            type="button"
                            role="radio"
                            aria-checked={active}
                            className={`ps-slot-pill${active ? " is-selected" : ""}`}
                            onClick={() => setPreferredTimeSlot(opt.value)}
                          >
                            <span className="ps-slot-title">{opt.title}</span>
                            <span className="ps-slot-detail">{opt.detail}</span>
                          </button>
                        );
                      })}
                    </div>
                  </div>
                </div>
              </fieldset>

              {/* Group 3: Contact Information */}
              <fieldset className="ps-book-group">
                <legend className="ps-book-group-title">Thông tin liên hệ</legend>
                <div className="ps-form-row">
                  <div className="ps-field">
                    <label htmlFor="ps-inq-name">
                      Họ và tên <span className="ps-req" aria-hidden="true">*</span>
                    </label>
                    <input
                      id="ps-inq-name"
                      name="customerName"
                      type="text"
                      className="ps-input"
                      data-testid="public-inquiry-name-input"
                      autoComplete="name"
                      maxLength={120}
                      placeholder="VD: Nguyễn Minh Anh…"
                      value={customerName}
                      onChange={(e) => {
                        setCustomerName(e.target.value);
                        if (touched.customerName) {
                          const msg = validateField("customerName", e.target.value);
                          setFieldErrors((prev) => {
                            const next = { ...prev };
                            if (msg) next.customerName = msg;
                            else delete next.customerName;
                            return next;
                          });
                        }
                      }}
                      onBlur={() => handleBlur("customerName")}
                      aria-invalid={Boolean(fieldErrors.customerName)}
                      aria-describedby={fieldErrors.customerName ? "ps-inq-name-err" : undefined}
                      required
                    />
                    {fieldErrors.customerName && (
                      <span id="ps-inq-name-err" className="ps-field-error">
                        {fieldErrors.customerName}
                      </span>
                    )}
                  </div>

                  <div className="ps-field">
                    <label htmlFor="ps-inq-phone">
                      Số điện thoại <span className="ps-req" aria-hidden="true">*</span>
                    </label>
                    <input
                      id="ps-inq-phone"
                      name="customerPhone"
                      type="tel"
                      inputMode="tel"
                      className="ps-input"
                      data-testid="public-inquiry-phone-input"
                      autoComplete="tel"
                      maxLength={40}
                      placeholder="VD: 0901 234 567…"
                      value={customerPhone}
                      onChange={(e) => {
                        setCustomerPhone(e.target.value);
                        if (touched.customerPhone) {
                          const msg = validateField("customerPhone", e.target.value);
                          setFieldErrors((prev) => {
                            const next = { ...prev };
                            if (msg) next.customerPhone = msg;
                            else delete next.customerPhone;
                            return next;
                          });
                        }
                      }}
                      onBlur={() => handleBlur("customerPhone")}
                      aria-invalid={Boolean(fieldErrors.customerPhone)}
                      aria-describedby={fieldErrors.customerPhone ? "ps-inq-phone-err" : undefined}
                      required
                    />
                    {fieldErrors.customerPhone && (
                      <span id="ps-inq-phone-err" className="ps-field-error">
                        {fieldErrors.customerPhone}
                      </span>
                    )}
                  </div>
                </div>

                <div className="ps-field">
                  <label htmlFor="ps-inq-email">
                    Email <span className="ps-opt-tag">(tùy chọn)</span>
                  </label>
                  <input
                    id="ps-inq-email"
                    name="customerEmail"
                    type="email"
                    spellCheck={false}
                    className="ps-input"
                    data-testid="public-inquiry-email-input"
                    autoComplete="email"
                    maxLength={254}
                    placeholder="tenban@email.com…"
                    value={customerEmail}
                    onChange={(e) => {
                      setCustomerEmail(e.target.value);
                      if (touched.customerEmail) {
                        const msg = validateField("customerEmail", e.target.value);
                        setFieldErrors((prev) => {
                          const next = { ...prev };
                          if (msg) next.customerEmail = msg;
                          else delete next.customerEmail;
                          return next;
                        });
                      }
                    }}
                    onBlur={() => handleBlur("customerEmail")}
                    aria-invalid={Boolean(fieldErrors.customerEmail)}
                    aria-describedby={fieldErrors.customerEmail ? "ps-inq-email-err" : undefined}
                  />
                  {fieldErrors.customerEmail && (
                    <span id="ps-inq-email-err" className="ps-field-error">
                      {fieldErrors.customerEmail}
                    </span>
                  )}
                </div>

                <div className="ps-field">
                  <div className="ps-field-head-inline">
                    <label htmlFor="ps-inq-message">
                      Ý tưởng &amp; ghi chú buổi chụp <span className="ps-opt-tag">(tùy chọn)</span>
                    </label>
                    <span className="ps-char-count">{customerMessage.length}/1500</span>
                  </div>
                  <textarea
                    id="ps-inq-message"
                    name="customerMessage"
                    className="ps-textarea"
                    data-testid="public-inquiry-message-input"
                    rows={3}
                    maxLength={1500}
                    placeholder="Chia sẻ ngắn gọn phong cách chụp, số người tham gia hoặc câu hỏi bạn muốn studio tư vấn…"
                    value={customerMessage}
                    onChange={(e) => setCustomerMessage(e.target.value)}
                  />
                </div>
              </fieldset>

              {/* Privacy Consent & Single Prominent Submission Action */}
              <div className="ps-book-submit-block">
                <label className="ps-consent-row" htmlFor="ps-inq-consent">
                  <input
                    id="ps-inq-consent"
                    type="checkbox"
                    data-testid="public-inquiry-consent-checkbox"
                    checked={privacyConsent}
                    onChange={(e) => {
                      setPrivacyConsent(e.target.checked);
                      if (e.target.checked && fieldErrors.privacyConsent) {
                        setFieldErrors((prev) => {
                          const next = { ...prev };
                          delete next.privacyConsent;
                          return next;
                        });
                      }
                    }}
                    aria-invalid={Boolean(fieldErrors.privacyConsent)}
                    aria-describedby={fieldErrors.privacyConsent ? "ps-inq-consent-err" : undefined}
                  />
                  <span>
                    Tôi đồng ý để <strong translate="no">{site.displayName}</strong> sử dụng thông
                    tin trên nhằm tư vấn và phản hồi yêu cầu đặt lịch này. Thông tin được bảo mật
                    riêng cho studio và không dùng để thu phí trực tuyến.
                  </span>
                </label>
                {fieldErrors.privacyConsent && (
                  <span id="ps-inq-consent-err" className="ps-field-error">
                    {fieldErrors.privacyConsent}
                  </span>
                )}

                <button
                  type="submit"
                  className="ps-btn-primary ps-book-submit-btn"
                  data-testid="public-inquiry-submit-btn"
                  disabled={submitting || site.isPreview}
                >
                  {submitting && <span className="ps-spinner" aria-hidden="true" />}
                  <span>
                    {site.isPreview
                      ? "Bản xem trước — Không gửi yêu cầu thật"
                      : submitting
                        ? "Đang gửi yêu cầu…"
                        : "Gửi yêu cầu đặt lịch"}
                  </span>
                </button>

                <p className="ps-book-disclaimer">
                  Yêu cầu này chưa giữ chỗ hay xác nhận lịch tự động.
                </p>

                {(site.contact.phone || site.contact.openingHours) && (
                  <p className="ps-book-mobile-coords">
                    {site.contact.phone && (
                      <>
                        Trao đổi trực tiếp:{" "}
                        <a href={`tel:${site.contact.phone.replace(/\s+/g, "")}`}>
                          {site.contact.phone}
                        </a>
                      </>
                    )}
                    {site.contact.phone && site.contact.openingHours ? " · " : ""}
                    {site.contact.openingHours && <span>{site.contact.openingHours}</span>}
                  </p>
                )}
              </div>
            </form>
          </div>
        </div>
      </div>
    </section>
  );
}
