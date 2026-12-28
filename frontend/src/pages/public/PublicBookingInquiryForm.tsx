import { useMemo, useState, type FormEvent } from "react";
import {
  PublicInquirySubmitError,
  submitPublicBookingInquiry,
  type PublicBookingInquiryReceiptDTO,
  type PublicStudioSiteDTO,
} from "../../api/client";

interface PublicBookingInquiryFormProps {
  site: PublicStudioSiteDTO;
  initialServiceSlug?: string | null;
  onBackToHome: () => void;
}

const TIME_SLOT_OPTIONS = [
  { value: "", label: "Linh hoạt — để studio tư vấn khung giờ phù hợp" },
  { value: "Buổi sáng (09:00 - 12:00)", label: "Buổi sáng (09:00 - 12:00)" },
  { value: "Buổi chiều (13:30 - 17:30)", label: "Buổi chiều (13:30 - 17:30)" },
  { value: "Cuối ngày (17:30 - 20:00)", label: "Cuối ngày (17:30 - 20:00)" },
];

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
  const parts = ymd.split("-");
  if (parts.length !== 3) return ymd;
  return `${parts[2]}/${parts[1]}/${parts[0]}`;
}

export function PublicBookingInquiryForm({
  site,
  initialServiceSlug,
  onBackToHome,
}: PublicBookingInquiryFormProps) {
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
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [receipt, setReceipt] = useState<PublicBookingInquiryReceiptDTO | null>(null);

  function validate(): Record<string, string> {
    const errs: Record<string, string> = {};
    if (customerName.trim().length < 2) {
      errs.customerName = "Vui lòng nhập họ và tên (tối thiểu 2 ký tự).";
    }
    const digits = customerPhone.replace(/[^0-9]/g, "");
    if (digits.length < 7 || digits.length > 15) {
      errs.customerPhone = "Vui lòng nhập số điện thoại liên hệ hợp lệ (7–15 chữ số).";
    }
    if (customerEmail.trim() && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(customerEmail.trim())) {
      errs.customerEmail = "Địa chỉ email không đúng định dạng.";
    }
    if (!preferredDate || preferredDate < todayVn) {
      errs.preferredDate = "Ngày chụp dự kiến cần từ hôm nay trở đi.";
    } else if (preferredDate > maxDateVn) {
      errs.preferredDate = "Ngày chụp dự kiến không vượt quá 12 tháng tới.";
    }
    if (!privacyConsent) {
      errs.privacyConsent = "Vui lòng xác nhận đồng ý để studio liên hệ tư vấn.";
    }
    return errs;
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (site.isPreview || submitting) return;

    const errs = validate();
    setFieldErrors(errs);
    setSubmitError(null);
    if (Object.keys(errs).length > 0) return;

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
            "Bạn vừa gửi một yêu cầu đặt lịch tương tự gần đây. Studio đã ghi nhận và sẽ sớm liên hệ lại.",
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
          "Không thể kết nối đến máy chủ. Bạn có thể nhấn Gửi lại — hệ thống đảm bảo không tạo yêu cầu trùng lặp.",
        );
      }
    } finally {
      setSubmitting(false);
    }
  }

  function handleStartAnother() {
    setReceipt(null);
    setSubmitError(null);
    setFieldErrors({});
    setCustomerMessage("");
    setIdempotencyKey(makeIdempotencyKey());
  }

  if (receipt) {
    return (
      <section className="ps-section" style={{ borderTop: "none" }} data-testid="public-inquiry-confirmation">
        <div className="ps-container">
          <div className="ps-receipt-card">
            <h1 className="ps-section-title">Đã tiếp nhận yêu cầu đặt lịch</h1>
            <p className="ps-receipt-disclaimer" data-testid="public-inquiry-disclaimer">
              {receipt.disclaimer}
            </p>

            <div className="ps-receipt-code-box">
              <span className="ps-info-label">Mã tham chiếu yêu cầu của bạn</span>
              <span className="ps-receipt-code" data-testid="public-inquiry-code">
                {receipt.inquiryCode}
              </span>
            </div>

            <div className="ps-info-panel" style={{ padding: "1.25rem" }}>
              <div className="ps-info-row">
                <span className="ps-info-label">Studio tiếp nhận</span>
                <span className="ps-info-value">{receipt.studioDisplayName}</span>
              </div>
              <div className="ps-info-row">
                <span className="ps-info-label">Gói dịch vụ quan tâm</span>
                <span className="ps-info-value">
                  {receipt.serviceName || "Tư vấn chung / Chưa chọn gói cụ thể"}
                </span>
              </div>
              <div className="ps-info-row">
                <span className="ps-info-label">Ngày chụp dự kiến</span>
                <span className="ps-info-value">
                  {formatVietnameseDate(receipt.preferredDate)}
                  {receipt.preferredTimeSlot ? ` · ${receipt.preferredTimeSlot}` : ""}
                </span>
              </div>
            </div>

            <div style={{ display: "flex", flexWrap: "wrap", gap: "0.75rem", paddingTop: "0.25rem" }}>
              <button type="button" className="ps-btn-primary" onClick={onBackToHome}>
                Quay về trang chủ studio
              </button>
              <button type="button" className="ps-btn-outline" onClick={handleStartAnother}>
                Gửi thêm yêu cầu khác
              </button>
            </div>
          </div>
        </div>
      </section>
    );
  }

  return (
    <section className="ps-section" style={{ borderTop: "none" }} data-testid="public-inquiry-page">
      <div className="ps-container">
        <div className="ps-section-head">
          <div>
            <h1 className="ps-section-title">Gửi yêu cầu đặt lịch</h1>
            <p className="ps-section-subtitle">
              Để lại thông tin và ngày chụp mong muốn. Đội ngũ {site.displayName} sẽ kiểm tra lịch
              trống và liên hệ xác nhận trực tiếp với bạn — không cần tạo tài khoản và không thu phí
              trực tuyến.
            </p>
          </div>
        </div>

        <div className="ps-inquiry-layout">
          <div className="ps-inquiry-card">
            {submitError && (
              <div
                className="ps-alert-error"
                role="alert"
                style={{ marginBottom: "1.25rem" }}
                data-testid="public-inquiry-error"
              >
                {submitError}
              </div>
            )}

            <form
              className="ps-form"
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

              <div className="ps-field">
                <label htmlFor="ps-inq-service">Gói chụp bạn quan tâm</label>
                <select
                  id="ps-inq-service"
                  className="ps-select"
                  data-testid="public-inquiry-service-select"
                  value={serviceSlug}
                  onChange={(e) => setServiceSlug(e.target.value)}
                >
                  <option value="">Tư vấn chung / Chưa chọn gói cụ thể</option>
                  {site.services.map((svc) => (
                    <option key={svc.slug} value={svc.slug}>
                      {svc.name}
                    </option>
                  ))}
                </select>
              </div>

              <div className="ps-form-row">
                <div className="ps-field">
                  <label htmlFor="ps-inq-date">
                    Ngày chụp dự kiến <span className="ps-req" aria-hidden="true">*</span>
                  </label>
                  <input
                    id="ps-inq-date"
                    type="date"
                    className="ps-input"
                    data-testid="public-inquiry-date-input"
                    min={todayVn}
                    max={maxDateVn}
                    value={preferredDate}
                    onChange={(e) => setPreferredDate(e.target.value)}
                    aria-invalid={Boolean(fieldErrors.preferredDate)}
                    aria-describedby={fieldErrors.preferredDate ? "ps-inq-date-err" : "ps-inq-date-hint"}
                    required
                  />
                  {fieldErrors.preferredDate ? (
                    <span id="ps-inq-date-err" className="ps-field-error">
                      {fieldErrors.preferredDate}
                    </span>
                  ) : (
                    <span id="ps-inq-date-hint" className="ps-field-hint">
                      Thời gian dự kiến sẽ được studio kiểm tra và xác nhận lại.
                    </span>
                  )}
                </div>

                <div className="ps-field">
                  <label htmlFor="ps-inq-time">Khung giờ mong muốn (tùy chọn)</label>
                  <select
                    id="ps-inq-time"
                    className="ps-select"
                    data-testid="public-inquiry-time-select"
                    value={preferredTimeSlot}
                    onChange={(e) => setPreferredTimeSlot(e.target.value)}
                  >
                    {TIME_SLOT_OPTIONS.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="ps-form-row">
                <div className="ps-field">
                  <label htmlFor="ps-inq-name">
                    Họ và tên <span className="ps-req" aria-hidden="true">*</span>
                  </label>
                  <input
                    id="ps-inq-name"
                    type="text"
                    className="ps-input"
                    data-testid="public-inquiry-name-input"
                    autoComplete="name"
                    maxLength={120}
                    placeholder="VD: Nguyễn Minh Anh"
                    value={customerName}
                    onChange={(e) => setCustomerName(e.target.value)}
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
                    Số điện thoại liên hệ <span className="ps-req" aria-hidden="true">*</span>
                  </label>
                  <input
                    id="ps-inq-phone"
                    type="tel"
                    className="ps-input"
                    data-testid="public-inquiry-phone-input"
                    autoComplete="tel"
                    maxLength={40}
                    placeholder="VD: 0901 234 567"
                    value={customerPhone}
                    onChange={(e) => setCustomerPhone(e.target.value)}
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
                <label htmlFor="ps-inq-email">Email (tùy chọn)</label>
                <input
                  id="ps-inq-email"
                  type="email"
                  className="ps-input"
                  data-testid="public-inquiry-email-input"
                  autoComplete="email"
                  maxLength={254}
                  placeholder="tenban@email.com"
                  value={customerEmail}
                  onChange={(e) => setCustomerEmail(e.target.value)}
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
                <label htmlFor="ps-inq-message">Ghi chú & ý tưởng buổi chụp (tùy chọn)</label>
                <textarea
                  id="ps-inq-message"
                  className="ps-textarea"
                  data-testid="public-inquiry-message-input"
                  rows={4}
                  maxLength={1500}
                  placeholder="Chia sẻ ngắn gọn phong cách chụp, số lượng người tham gia hoặc câu hỏi bạn muốn studio tư vấn..."
                  value={customerMessage}
                  onChange={(e) => setCustomerMessage(e.target.value)}
                />
                <span className="ps-field-hint">{customerMessage.length}/1500 ký tự</span>
              </div>

              <div className="ps-consent-box">
                <label className="ps-consent-label">
                  <input
                    type="checkbox"
                    data-testid="public-inquiry-consent-checkbox"
                    checked={privacyConsent}
                    onChange={(e) => setPrivacyConsent(e.target.checked)}
                    aria-invalid={Boolean(fieldErrors.privacyConsent)}
                  />
                  <span>
                    Tôi đồng ý để <strong>{site.displayName}</strong> sử dụng thông tin liên hệ trên
                    nhằm tư vấn và phản hồi yêu cầu đặt lịch này. Thông tin được bảo mật riêng cho
                    studio và không dùng cho mục đích thanh toán trực tuyến.
                  </span>
                </label>
                {fieldErrors.privacyConsent && (
                  <span className="ps-field-error">{fieldErrors.privacyConsent}</span>
                )}
              </div>

              <div style={{ display: "flex", flexWrap: "wrap", gap: "0.75rem", alignItems: "center" }}>
                <button
                  type="submit"
                  className="ps-btn-primary"
                  data-testid="public-inquiry-submit-btn"
                  disabled={submitting || site.isPreview}
                >
                  {site.isPreview
                    ? "Bản xem trước — Không gửi yêu cầu thật"
                    : submitting
                      ? "Đang gửi yêu cầu…"
                      : "Gửi yêu cầu đặt lịch"}
                </button>
                <span className="ps-field-hint">
                  Yêu cầu này chưa giữ chỗ hay xác nhận lịch tự động.
                </span>
              </div>
            </form>
          </div>

          <aside className="ps-info-panel" aria-label="Lưu ý quy trình đặt lịch">
            <div className="ps-info-row">
              <span className="ps-info-label">Quy trình tiếp nhận</span>
              <span className="ps-info-value">
                1. Bạn gửi yêu cầu với ngày dự kiến và gói chụp quan tâm.
                <br />
                2. Nhân sự {site.displayName} kiểm tra lịch phòng chụp & ekip thực tế.
                <br />
                3. Studio liên hệ lại qua điện thoại hoặc email để chốt lịch chính thức.
              </span>
            </div>
            {site.contact.phone && (
              <div className="ps-info-row">
                <span className="ps-info-label">Cần trao đổi gấp?</span>
                <span className="ps-info-value">
                  <a href={`tel:${site.contact.phone.replace(/\s+/g, "")}`}>
                    {site.contact.phone}
                  </a>
                </span>
              </div>
            )}
            {site.contact.openingHours && (
              <div className="ps-info-row">
                <span className="ps-info-label">Giờ tư vấn</span>
                <span className="ps-info-value">{site.contact.openingHours}</span>
              </div>
            )}
          </aside>
        </div>
      </div>
    </section>
  );
}
