import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import {
  fetchPublicCostumeCatalog,
  fetchPublicCostumeDetail,
  PublicInquirySubmitError,
  submitPublicRentalInquiry,
  type PublicCostumeCatalogDTO,
  type PublicCostumeListingDTO,
  type PublicRentalInquiryReceiptDTO,
  type PublicStudioSiteDTO,
  type ReferencePriceUnit,
} from "../../api/client";

const PRICE_UNIT_LABELS: Record<ReferencePriceUnit, string> = {
  per_day: "/ ngày",
  per_session: "/ buổi chụp",
  per_event: "/ sự kiện",
};

function formatVnd(amount: number): string {
  return `${new Intl.NumberFormat("vi-VN").format(amount)} ₫`;
}

function formatDateVi(isoDate: string): string {
  const parts = isoDate.split("-");
  if (parts.length !== 3) return isoDate;
  return `${parts[2]}/${parts[1]}/${parts[0]}`;
}

function defaultStartDateStr(): string {
  const d = new Date(Date.now() + 3 * 86400_000);
  return d.toISOString().slice(0, 10);
}

function defaultEndDateStr(): string {
  const d = new Date(Date.now() + 5 * 86400_000);
  return d.toISOString().slice(0, 10);
}

function generateIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return `rinq-${crypto.randomUUID()}`;
  }
  return `rinq-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

// ============================================================================
// 1. PUBLIC COSTUME CATALOG (Search, Category Filter, Bounded Pagination)
// ============================================================================

interface CatalogProps {
  site: PublicStudioSiteDTO;
  resolveMedia: (url: string | null | undefined) => string | null;
  onOpenDetail: (costumeSlug: string) => void;
  onStartInquiry: (costumeSlug: string, sizeLabel?: string | null) => void;
}

export function PublicCostumeCatalogSection({
  site,
  resolveMedia,
  onOpenDetail,
  onStartInquiry,
}: CatalogProps) {
  const [searchInput, setSearchInput] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [selectedCategory, setSelectedCategory] = useState<string>("all");
  const [offset, setOffset] = useState(0);
  const [catalog, setCatalog] = useState<PublicCostumeCatalogDTO | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const limit = 12;

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedSearch(searchInput.trim());
      setOffset(0);
    }, 260);
    return () => window.clearTimeout(timer);
  }, [searchInput]);

  useEffect(() => {
    const ctrl = new AbortController();
    setLoading(true);
    setError(null);
    fetchPublicCostumeCatalog(
      site.slug,
      { search: debouncedSearch, category: selectedCategory, limit, offset },
      ctrl.signal,
    )
      .then((data) => {
        if (!ctrl.signal.aborted) {
          setCatalog(data);
        }
      })
      .catch((err: unknown) => {
        if (ctrl.signal.aborted) return;
        setError(err instanceof Error ? err.message : "Không thể tải danh mục trang phục.");
      })
      .finally(() => {
        if (!ctrl.signal.aborted) setLoading(false);
      });
    return () => ctrl.abort();
  }, [debouncedSearch, offset, selectedCategory, site.slug]);

  const total = catalog?.total ?? 0;
  const pageCount = Math.max(1, Math.ceil(total / limit));
  const currentPage = Math.floor(offset / limit) + 1;

  return (
    <section className="ps-section" data-testid="public-costume-catalog-section">
      <div className="ps-container">
        <div className="ps-section-head">
          <div>
            <h1 className="ps-section-title">Tủ trang phục cho thuê</h1>
            <p className="ps-section-subtitle">
              Khám phá bộ sưu tập váy cưới và áo dài tại {site.displayName}. Chọn mẫu ưng ý để gửi yêu cầu kiểm tra lịch trống trực tiếp với studio.
            </p>
          </div>
          <button
            type="button"
            className="ps-btn-primary"
            data-testid="public-catalog-inquire-top-btn"
            onClick={() => onStartInquiry(catalog?.items[0]?.publicSlug ?? "")}
            disabled={!catalog || catalog.items.length === 0}
          >
            Gửi yêu cầu thuê trang phục
          </button>
        </div>

        {/* Search & Category Controls */}
        <div className="ps-costume-toolbar">
          <div className="ps-costume-search-wrap">
            <label htmlFor="ps-costume-search" className="ps-sr-only">
              Tìm trang phục theo tên hoặc chất liệu
            </label>
            <input
              id="ps-costume-search"
              type="search"
              className="ps-costume-search-input"
              data-testid="public-costume-search-input"
              placeholder="Tìm áo dài, váy cưới, lụa, satin…"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
            />
          </div>

          {catalog && catalog.categories.length > 0 && (
            <div className="ps-filter-pills" role="group" aria-label="Lọc theo danh mục trang phục">
              <button
                type="button"
                className={`ps-pill${selectedCategory === "all" ? " is-active" : ""}`}
                data-testid="public-costume-cat-all"
                onClick={() => {
                  setSelectedCategory("all");
                  setOffset(0);
                }}
              >
                Tất cả ({catalog.categories.reduce((acc, c) => acc + c.itemCount, 0)})
              </button>
              {catalog.categories.map((cat) => (
                <button
                  key={cat.slug}
                  type="button"
                  className={`ps-pill${selectedCategory === cat.slug ? " is-active" : ""}`}
                  data-testid={`public-costume-cat-${cat.slug}`}
                  onClick={() => {
                    setSelectedCategory(cat.slug);
                    setOffset(0);
                  }}
                >
                  {cat.name} ({cat.itemCount})
                </button>
              ))}
            </div>
          )}
        </div>

        {error && (
          <div className="ps-empty" role="alert">
            {error}
          </div>
        )}

        {loading && !catalog ? (
          <div className="ps-costume-grid" role="status" aria-busy="true">
            {[0, 1, 2].map((i) => (
              <div key={i} className="ps-costume-skeleton" />
            ))}
          </div>
        ) : catalog && catalog.items.length === 0 ? (
          <div className="ps-empty" data-testid="public-costume-empty">
            {debouncedSearch || selectedCategory !== "all"
              ? "Không tìm thấy mẫu trang phục phù hợp với từ khóa hoặc danh mục đã chọn."
              : "Studio đang cập nhật danh mục trang phục cho thuê. Vui lòng quay lại sau."}
          </div>
        ) : (
          <>
            <div className="ps-costume-grid" data-testid="public-costume-grid">
              {catalog?.items.map((item) => {
                const imgSrc = resolveMedia(item.coverImageUrl);
                const uniqueSizes = Array.from(
                  new Set(item.availableSizes.map((s) => s.sizeLabel)),
                );
                return (
                  <article
                    key={item.publicSlug}
                    className="ps-costume-card"
                    data-testid={`public-costume-card-${item.publicSlug}`}
                  >
                    <button
                      type="button"
                      className="ps-costume-media-btn"
                      onClick={() => onOpenDetail(item.publicSlug)}
                      aria-label={`Xem chi tiết ${item.title}`}
                    >
                      {imgSrc ? (
                        <img
                          src={imgSrc}
                          alt={item.title}
                          width={480}
                          height={640}
                          loading="lazy"
                          className="ps-costume-img"
                        />
                      ) : (
                        <div className="ps-costume-placeholder" aria-hidden="true">
                          <span>{site.displayName}</span>
                        </div>
                      )}
                    </button>

                    <div className="ps-costume-body">
                      {item.categoryName && (
                        <span className="ps-costume-cat">{item.categoryName}</span>
                      )}
                      <h2 className="ps-costume-title">
                        <button
                          type="button"
                          className="ps-costume-title-btn"
                          onClick={() => onOpenDetail(item.publicSlug)}
                        >
                          {item.title}
                        </button>
                      </h2>
                      <div className="ps-costume-meta-row">
                        {item.showReferencePrice && item.referencePriceVnd !== null ? (
                          <span className="ps-costume-price">
                            Tham khảo: {formatVnd(item.referencePriceVnd)}{" "}
                            {PRICE_UNIT_LABELS[item.referencePriceUnit]}
                          </span>
                        ) : (
                          <span className="ps-costume-price-muted">Liên hệ báo giá thuê</span>
                        )}
                      </div>
                      {uniqueSizes.length > 0 && (
                        <div className="ps-size-chips" aria-label="Các size hiện có">
                          {uniqueSizes.map((sz) => (
                            <span key={sz} className="ps-size-chip">
                              {sz}
                            </span>
                          ))}
                        </div>
                      )}
                      <div className="ps-costume-card-actions">
                        <button
                          type="button"
                          className="ps-text-link"
                          data-testid={`public-costume-detail-btn-${item.publicSlug}`}
                          onClick={() => onOpenDetail(item.publicSlug)}
                        >
                          Xem chi tiết
                        </button>
                        <button
                          type="button"
                          className="ps-text-link"
                          data-testid={`public-costume-inquire-btn-${item.publicSlug}`}
                          onClick={() => onStartInquiry(item.publicSlug, uniqueSizes[0] ?? null)}
                        >
                          Gửi yêu cầu thuê
                        </button>
                      </div>
                    </div>
                  </article>
                );
              })}
            </div>

            {pageCount > 1 && (
              <nav className="ps-pagination" aria-label="Phân trang danh mục trang phục">
                <button
                  type="button"
                  className="ps-btn-outline"
                  disabled={offset === 0}
                  onClick={() => setOffset(Math.max(0, offset - limit))}
                >
                  Trang trước
                </button>
                <span className="ps-pagination-info">
                  Trang {currentPage} / {pageCount} ({total} mẫu)
                </span>
                <button
                  type="button"
                  className="ps-btn-outline"
                  disabled={offset + limit >= total}
                  onClick={() => setOffset(offset + limit)}
                >
                  Trang sau
                </button>
              </nav>
            )}
          </>
        )}
      </div>
    </section>
  );
}

// ============================================================================
// 2. COSTUME DETAIL PRESENTATION (Gallery + Size Selection + Non-Binding CTA)
// ============================================================================

interface DetailProps {
  site: PublicStudioSiteDTO;
  costumeSlug: string;
  resolveMedia: (url: string | null | undefined) => string | null;
  onBackToCatalog: () => void;
  onStartInquiry: (costumeSlug: string, sizeLabel?: string | null) => void;
}

export function PublicCostumeDetailSection({
  site,
  costumeSlug,
  resolveMedia,
  onBackToCatalog,
  onStartInquiry,
}: DetailProps) {
  const [costume, setCostume] = useState<PublicCostumeListingDTO | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [activePhotoIdx, setActivePhotoIdx] = useState(0);
  const [selectedSize, setSelectedSize] = useState<string | null>(null);

  useEffect(() => {
    const ctrl = new AbortController();
    setLoading(true);
    setError(null);
    setActivePhotoIdx(0);
    fetchPublicCostumeDetail(site.slug, costumeSlug, ctrl.signal)
      .then((data) => {
        if (!ctrl.signal.aborted) {
          setCostume(data);
          setSelectedSize(data.availableSizes[0]?.sizeLabel ?? null);
        }
      })
      .catch((err: unknown) => {
        if (!ctrl.signal.aborted) {
          setError(err instanceof Error ? err.message : "Không tìm thấy mẫu trang phục này.");
        }
      })
      .finally(() => {
        if (!ctrl.signal.aborted) setLoading(false);
      });
    return () => ctrl.abort();
  }, [costumeSlug, site.slug]);

  const uniqueSizes = useMemo(
    () => (costume ? Array.from(new Set(costume.availableSizes.map((s) => s.sizeLabel))) : []),
    [costume],
  );

  const photos = useMemo(() => {
    if (!costume) return [];
    const list = costume.galleryImageUrls.length > 0
      ? costume.galleryImageUrls
      : costume.coverImageUrl
        ? [costume.coverImageUrl]
        : [];
    return list.map((u) => resolveMedia(u)).filter((u): u is string => Boolean(u));
  }, [costume, resolveMedia]);

  return (
    <section className="ps-section" data-testid="public-costume-detail-section">
      <div className="ps-container">
        <button
          type="button"
          className="ps-text-link"
          style={{ marginBottom: "1.5rem" }}
          onClick={onBackToCatalog}
        >
          ← Quay lại tủ trang phục
        </button>

        {loading ? (
          <div className="ps-empty" role="status" aria-busy="true">
            Đang tải thông tin trang phục…
          </div>
        ) : error || !costume ? (
          <div className="ps-empty" role="alert">
            {error ?? "Trang phục hiện không khả dụng."}
          </div>
        ) : (
          <div className="ps-costume-detail-grid">
            {/* Left: Photography-Led Gallery */}
            <div className="ps-costume-gallery">
              <div className="ps-costume-main-frame">
                {photos[activePhotoIdx] ? (
                  <img
                    src={photos[activePhotoIdx]}
                    alt={costume.title}
                    width={720}
                    height={960}
                    className="ps-costume-main-img"
                  />
                ) : (
                  <div className="ps-costume-placeholder" aria-hidden="true">
                    <span>{site.displayName}</span>
                  </div>
                )}
              </div>
              {photos.length > 1 && (
                <div className="ps-costume-thumbs" role="group" aria-label="Ảnh chi tiết trang phục">
                  {photos.map((src, idx) => (
                    <button
                      key={src}
                      type="button"
                      className={`ps-costume-thumb-btn${idx === activePhotoIdx ? " is-active" : ""}`}
                      onClick={() => setActivePhotoIdx(idx)}
                      aria-label={`Xem ảnh ${idx + 1}`}
                    >
                      <img src={src} alt={`${costume.title} — ảnh ${idx + 1}`} width={88} height={116} />
                    </button>
                  ))}
                </div>
              )}
            </div>

            {/* Right: Editorial Details & Size Selector */}
            <div className="ps-costume-detail-info">
              {costume.categoryName && (
                <span className="ps-costume-cat">{costume.categoryName}</span>
              )}
              <h1 className="ps-section-title" data-testid="public-costume-detail-title">
                {costume.title}
              </h1>

              {costume.showReferencePrice && costume.referencePriceVnd !== null ? (
                <div className="ps-costume-price-box">
                  <span className="ps-costume-price-lg">
                    Giá thuê tham khảo: {formatVnd(costume.referencePriceVnd)}{" "}
                    {PRICE_UNIT_LABELS[costume.referencePriceUnit]}
                  </span>
                  <span className="ps-costume-price-note">
                    Giá chính thức và điều khoản đặt cọc sẽ được studio tư vấn trực tiếp sau khi kiểm tra lịch trống.
                  </span>
                </div>
              ) : (
                <p className="ps-costume-price-muted">
                  Liên hệ trực tiếp để nhận báo giá thuê phù hợp với thời gian sử dụng.
                </p>
              )}

              {costume.description && (
                <p className="ps-costume-detail-desc">{costume.description}</p>
              )}

              {uniqueSizes.length > 0 && (
                <div className="ps-costume-size-group">
                  <span className="ps-costume-size-label">Chọn size dự kiến</span>
                  <div className="ps-size-pills" role="radiogroup" aria-label="Chọn size trang phục">
                    {uniqueSizes.map((sz) => (
                      <button
                        key={sz}
                        type="button"
                        role="radio"
                        aria-checked={selectedSize === sz}
                        data-testid={`public-costume-size-${sz}`}
                        className={`ps-size-pill${selectedSize === sz ? " is-selected" : ""}`}
                        onClick={() => setSelectedSize(sz)}
                      >
                        Size {sz}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              <div className="ps-costume-detail-cta">
                <button
                  type="button"
                  className="ps-btn-primary"
                  data-testid="public-costume-detail-inquire-btn"
                  onClick={() => onStartInquiry(costume.publicSlug, selectedSize)}
                >
                  Gửi yêu cầu thuê trang phục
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

              <p className="ps-costume-disclaimer">
                Lưu ý: Yêu cầu thuê trang phục mang tính chất tư vấn và kiểm tra tồn kho thực tế — chưa phải là đơn thuê đã xác nhận hay giữ trang phục tự động.
              </p>
            </div>
          </div>
        )}
      </div>
    </section>
  );
}

// ============================================================================
// 3. NON-BINDING RENTAL INQUIRY FORM & EDITORIAL SUCCESS RECEIPT
// ============================================================================

interface SelectedCostumeRow {
  costumeSlug: string;
  preferredSizeLabel: string;
  quantity: number;
}

interface InquiryFormProps {
  site: PublicStudioSiteDTO;
  initialCostumeSlug?: string | null;
  initialSizeLabel?: string | null;
  resolveMedia: (url: string | null | undefined) => string | null;
  onBackToCatalog: () => void;
  onBackToHome: () => void;
}

export function PublicRentalInquirySection({
  site,
  initialCostumeSlug,
  initialSizeLabel,
  resolveMedia,
  onBackToCatalog,
  onBackToHome,
}: InquiryFormProps) {
  const [costumes, setCostumes] = useState<PublicCostumeListingDTO[]>([]);
  const [loadingCatalog, setLoadingCatalog] = useState(true);

  const [selectedRows, setSelectedRows] = useState<SelectedCostumeRow[]>(() =>
    initialCostumeSlug
      ? [
          {
            costumeSlug: initialCostumeSlug,
            preferredSizeLabel: initialSizeLabel ?? "",
            quantity: 1,
          },
        ]
      : [],
  );
  const [startDate, setStartDate] = useState(defaultStartDateStr);
  const [endDate, setEndDate] = useState(defaultEndDateStr);
  const [customerName, setCustomerName] = useState("");
  const [customerPhone, setCustomerPhone] = useState("");
  const [customerEmail, setCustomerEmail] = useState("");
  const [customerNotes, setCustomerNotes] = useState("");
  const [privacyConsent, setPrivacyConsent] = useState(false);
  const [honeypot, setHoneypot] = useState("");

  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [receipt, setReceipt] = useState<PublicRentalInquiryReceiptDTO | null>(null);
  const [copiedCode, setCopiedCode] = useState(false);
  const idemKeyRef = useRef<string>(generateIdempotencyKey());

  useEffect(() => {
    const ctrl = new AbortController();
    setLoadingCatalog(true);
    fetchPublicCostumeCatalog(site.slug, { limit: 50, offset: 0 }, ctrl.signal)
      .then((data) => {
        if (ctrl.signal.aborted) return;
        setCostumes(data.items);
        setSelectedRows((prev) => {
          if (prev.length > 0) return prev;
          if (data.items.length > 0) {
            return [
              {
                costumeSlug: data.items[0].publicSlug,
                preferredSizeLabel: data.items[0].availableSizes[0]?.sizeLabel ?? "",
                quantity: 1,
              },
            ];
          }
          return [];
        });
      })
      .catch(() => {
        // Handled cleanly if list empty
      })
      .finally(() => {
        if (!ctrl.signal.aborted) setLoadingCatalog(false);
      });
    return () => ctrl.abort();
  }, [site.slug]);

  const costumeMap = useMemo(() => {
    const map = new Map<string, PublicCostumeListingDTO>();
    for (const c of costumes) map.set(c.publicSlug, c);
    return map;
  }, [costumes]);

  const leadCostume = selectedRows[0] ? costumeMap.get(selectedRows[0].costumeSlug) : costumes[0];
  const visualPhoto =
    resolveMedia(leadCostume?.coverImageUrl) ?? resolveMedia(site.heroImageUrl);

  const addAnotherCostume = useCallback(() => {
    const used = new Set(selectedRows.map((r) => r.costumeSlug));
    const next = costumes.find((c) => !used.has(c.publicSlug)) ?? costumes[0];
    if (!next) return;
    setSelectedRows((prev) => [
      ...prev,
      {
        costumeSlug: next.publicSlug,
        preferredSizeLabel: next.availableSizes[0]?.sizeLabel ?? "",
        quantity: 1,
      },
    ]);
  }, [costumes, selectedRows]);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (submitting) return;
    setErrorMsg(null);

    if (selectedRows.length === 0) {
      setErrorMsg("Vui lòng chọn ít nhất một mẫu trang phục bạn muốn hỏi thuê.");
      return;
    }
    if (!startDate || !endDate || endDate < startDate) {
      setErrorMsg("Ngày trả dự kiến phải bằng hoặc sau ngày bắt đầu thuê.");
      return;
    }
    if (!privacyConsent) {
      setErrorMsg("Vui lòng xác nhận đồng ý để studio liên hệ tư vấn.");
      return;
    }

    setSubmitting(true);
    try {
      const res = await submitPublicRentalInquiry(
        site.slug,
        {
          items: selectedRows.map((row) => ({
            costumeSlug: row.costumeSlug,
            preferredSizeLabel: row.preferredSizeLabel.trim() || null,
            quantity: row.quantity,
          })),
          requestedStartDate: startDate,
          requestedEndDate: endDate,
          customerName: customerName.trim(),
          customerPhone: customerPhone.trim(),
          customerEmail: customerEmail.trim() || null,
          customerNotes: customerNotes.trim() || null,
          privacyConsentAccepted: true,
          website: honeypot || undefined,
        },
        idemKeyRef.current,
      );
      setReceipt(res);
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (err) {
      if (err instanceof PublicInquirySubmitError) {
        if (err.code === "IDEMPOTENCY_CONFLICT") {
          idemKeyRef.current = generateIdempotencyKey();
        }
        setErrorMsg(err.message);
      } else {
        setErrorMsg("Không thể gửi yêu cầu lúc này. Vui lòng thử lại sau.");
      }
    } finally {
      setSubmitting(false);
    }
  }

  async function handleCopyCode(code: string) {
    try {
      await navigator.clipboard.writeText(code);
      setCopiedCode(true);
      window.setTimeout(() => setCopiedCode(false), 2400);
    } catch {
      setCopiedCode(false);
    }
  }

  // Polished Editorial Confirmation Receipt (strictly non-binding & PII-free!)
  if (receipt) {
    return (
      <section className="ps-section" data-testid="public-rental-inquiry-confirmation">
        <div className="ps-container">
          <div className="ps-confirm-card">
            <div className="ps-confirm-check" aria-hidden="true">
              ✓
            </div>
            <h1 className="ps-confirm-title">Đã tiếp nhận yêu cầu thuê trang phục</h1>
            <p className="ps-confirm-subtitle">
              Cảm ơn bạn đã gửi yêu cầu đến <strong>{receipt.studioDisplayName}</strong>. Đội ngũ sẽ kiểm tra tình trạng thực tế từng mẫu trang phục trong khoảng ngày bạn chọn và liên hệ tư vấn trực tiếp.
            </p>

            <div className="ps-confirm-code-box">
              <span className="ps-confirm-code-label">Mã tham chiếu yêu cầu</span>
              <div className="ps-confirm-code-row">
                <strong className="ps-confirm-code" data-testid="public-rental-inquiry-code">
                  {receipt.inquiryCode}
                </strong>
                <button
                  type="button"
                  className="ps-btn-outline"
                  style={{ minHeight: "36px", padding: "0.35rem 0.85rem", fontSize: "0.82rem" }}
                  onClick={() => void handleCopyCode(receipt.inquiryCode)}
                >
                  {copiedCode ? "Đã sao chép" : "Sao chép mã"}
                </button>
              </div>
            </div>

            <div className="ps-confirm-summary">
              <div className="ps-confirm-row">
                <span>Thời gian dự kiến</span>
                <strong>
                  {formatDateVi(receipt.requestedStartDate)} – {formatDateVi(receipt.requestedEndDate)}
                </strong>
              </div>
              {receipt.items.map((it, idx) => (
                <div key={`${it.costumeSlug}-${idx}`} className="ps-confirm-row">
                  <span>{it.productName}</span>
                  <strong>
                    {it.preferredSizeLabel ? `Size ${it.preferredSizeLabel} · ` : ""}SL: {it.quantity}
                  </strong>
                </div>
              ))}
            </div>

            <p className="ps-confirm-disclaimer">{receipt.disclaimer}</p>

            <div className="ps-confirm-actions">
              <button
                type="button"
                className="ps-btn-primary"
                onClick={onBackToCatalog}
              >
                Tiếp tục xem tủ trang phục
              </button>
              <button
                type="button"
                className="ps-btn-outline"
                onClick={onBackToHome}
              >
                Về trang chủ {site.displayName}
              </button>
            </div>
          </div>
        </div>
      </section>
    );
  }

  return (
    <section className="ps-section" data-testid="public-rental-inquiry-page">
      <div className="ps-container">
        <button
          type="button"
          className="ps-text-link"
          style={{ marginBottom: "1.25rem" }}
          onClick={onBackToCatalog}
        >
          ← Quay lại tủ trang phục
        </button>

        <div className="ps-booking-editorial-grid">
          {/* Left: Visual Editorial Photography Column */}
          <aside className="ps-booking-visual-col">
            <div className="ps-booking-visual-frame">
              {visualPhoto ? (
                <img
                  src={visualPhoto}
                  alt={leadCostume?.title ?? site.displayName}
                  width={600}
                  height={780}
                  className="ps-booking-visual-img"
                />
              ) : (
                <div className="ps-costume-placeholder" aria-hidden="true">
                  <span>{site.displayName}</span>
                </div>
              )}
            </div>
            <div className="ps-booking-visual-caption">
              <p className="ps-booking-visual-studio">{site.displayName}</p>
              <p className="ps-booking-visual-note">
                Yêu cầu này giúp đội ngũ kiểm tra tình trạng sẵn sàng của từng chiếc trang phục và hẹn lịch thử đồ trực tiếp cho bạn — không tự động giữ hàng hay yêu cầu thanh toán trực tuyến.
              </p>
            </div>
          </aside>

          {/* Right: Refined Rental Inquiry Form */}
          <form className="ps-booking-form-card" onSubmit={(e) => void handleSubmit(e)}>
            <h1 className="ps-section-title" style={{ marginBottom: "0.35rem" }}>
              Gửi yêu cầu thuê trang phục
            </h1>
            <p className="ps-section-subtitle" style={{ marginBottom: "1.5rem" }}>
              Chọn mẫu trang phục, size dự kiến và khoảng ngày bạn cần sử dụng.
            </p>

            {errorMsg && (
              <div className="ps-form-error" role="alert" aria-live="polite">
                {errorMsg}
              </div>
            )}

            {/* Selected Costumes */}
            <div className="ps-rental-items-block">
              <div className="ps-rental-items-head">
                <span className="ps-field-label">
                  Trang phục quan tâm <span aria-hidden="true">*</span>
                </span>
                {costumes.length > 1 && selectedRows.length < 5 && (
                  <button
                    type="button"
                    className="ps-text-link"
                    onClick={addAnotherCostume}
                  >
                    + Thêm mẫu khác
                  </button>
                )}
              </div>

              {loadingCatalog ? (
                <p className="ps-field-hint">Đang tải danh sách trang phục…</p>
              ) : (
                <div className="ps-rental-selected-list">
                  {selectedRows.map((row, idx) => {
                    const matched = costumeMap.get(row.costumeSlug);
                    const sizes = matched
                      ? Array.from(new Set(matched.availableSizes.map((s) => s.sizeLabel)))
                      : [];
                    return (
                      <div key={idx} className="ps-rental-row-card">
                        <div className="ps-rental-row-fields">
                          <label className="ps-field">
                            <span className="ps-field-label">Mẫu trang phục</span>
                            <select
                              data-testid={`public-rental-costume-select-${idx}`}
                              value={row.costumeSlug}
                              onChange={(e) => {
                                const slugVal = e.target.value;
                                const nextObj = costumeMap.get(slugVal);
                                const nextSize = nextObj?.availableSizes[0]?.sizeLabel ?? "";
                                setSelectedRows((prev) =>
                                  prev.map((r, i) =>
                                    i === idx
                                      ? { ...r, costumeSlug: slugVal, preferredSizeLabel: nextSize }
                                      : r,
                                  ),
                                );
                              }}
                              required
                            >
                              {costumes.map((c) => (
                                <option key={c.publicSlug} value={c.publicSlug}>
                                  {c.title}
                                </option>
                              ))}
                            </select>
                          </label>

                          <label className="ps-field">
                            <span className="ps-field-label">Size mong muốn</span>
                            {sizes.length > 0 ? (
                              <select
                                data-testid={`public-rental-size-select-${idx}`}
                                value={row.preferredSizeLabel}
                                onChange={(e) =>
                                  setSelectedRows((prev) =>
                                    prev.map((r, i) =>
                                      i === idx ? { ...r, preferredSizeLabel: e.target.value } : r,
                                    ),
                                  )
                                }
                              >
                                <option value="">Cần tư vấn size</option>
                                {sizes.map((sz) => (
                                  <option key={sz} value={sz}>
                                    Size {sz}
                                  </option>
                                ))}
                              </select>
                            ) : (
                              <input
                                type="text"
                                placeholder="VD: S, M hoặc số đo…"
                                value={row.preferredSizeLabel}
                                onChange={(e) =>
                                  setSelectedRows((prev) =>
                                    prev.map((r, i) =>
                                      i === idx ? { ...r, preferredSizeLabel: e.target.value } : r,
                                    ),
                                  )
                                }
                              />
                            )}
                          </label>
                        </div>

                        {selectedRows.length > 1 && (
                          <button
                            type="button"
                            className="ps-text-link"
                            style={{ fontSize: "0.8rem" }}
                            onClick={() =>
                              setSelectedRows((prev) => prev.filter((_, i) => i !== idx))
                            }
                          >
                            Bỏ mẫu này
                          </button>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </div>

            {/* Requested Rental Dates */}
            <div className="ps-form-two-col">
              <label className="ps-field">
                <span className="ps-field-label">
                  Ngày nhận dự kiến <span aria-hidden="true">*</span>
                </span>
                <input
                  type="date"
                  data-testid="public-rental-start-date"
                  value={startDate}
                  onChange={(e) => setStartDate(e.target.value)}
                  required
                />
              </label>
              <label className="ps-field">
                <span className="ps-field-label">
                  Ngày trả dự kiến <span aria-hidden="true">*</span>
                </span>
                <input
                  type="date"
                  data-testid="public-rental-end-date"
                  value={endDate}
                  onChange={(e) => setEndDate(e.target.value)}
                  required
                />
              </label>
            </div>

            {/* Customer Contact Fields */}
            <div className="ps-form-two-col">
              <label className="ps-field">
                <span className="ps-field-label">
                  Họ và tên <span aria-hidden="true">*</span>
                </span>
                <input
                  type="text"
                  autoComplete="name"
                  data-testid="public-rental-name-input"
                  placeholder="VD: Nguyễn Minh Châu…"
                  value={customerName}
                  onChange={(e) => setCustomerName(e.target.value)}
                  required
                />
              </label>
              <label className="ps-field">
                <span className="ps-field-label">
                  Số điện thoại <span aria-hidden="true">*</span>
                </span>
                <input
                  type="tel"
                  autoComplete="tel"
                  data-testid="public-rental-phone-input"
                  placeholder="VD: 0909 123 456…"
                  value={customerPhone}
                  onChange={(e) => setCustomerPhone(e.target.value)}
                  required
                />
              </label>
            </div>

            <label className="ps-field">
              <span className="ps-field-label">Email (tùy chọn)</span>
              <input
                type="email"
                autoComplete="email"
                spellCheck={false}
                data-testid="public-rental-email-input"
                placeholder="VD: minhchau@example.com…"
                value={customerEmail}
                onChange={(e) => setCustomerEmail(e.target.value)}
              />
            </label>

            <label className="ps-field">
              <span className="ps-field-label">Ghi chú thêm (tùy chọn)</span>
              <textarea
                rows={3}
                data-testid="public-rental-notes-input"
                placeholder="VD: Lịch muốn ghé thử đồ, chiều cao/cân nặng hoặc yêu cầu phụ kiện đi kèm…"
                value={customerNotes}
                onChange={(e) => setCustomerNotes(e.target.value)}
              />
            </label>

            {/* Hidden Honeypot */}
            <input
              type="text"
              tabIndex={-1}
              autoComplete="off"
              aria-hidden="true"
              style={{ position: "absolute", left: "-9999px", width: 1, height: 1 }}
              value={honeypot}
              onChange={(e) => setHoneypot(e.target.value)}
            />

            <label className="ps-consent-row">
              <input
                type="checkbox"
                data-testid="public-rental-consent-checkbox"
                checked={privacyConsent}
                onChange={(e) => setPrivacyConsent(e.target.checked)}
                required
              />
              <span>
                Tôi đồng ý cung cấp thông tin liên hệ để {site.displayName} kiểm tra lịch trống trang phục và tư vấn. Tôi hiểu rằng đây là yêu cầu tư vấn, chưa phải xác nhận giữ trang phục.
              </span>
            </label>

            <button
              type="submit"
              className="ps-btn-primary"
              style={{ width: "100%", marginTop: "0.75rem" }}
              data-testid="public-rental-submit-btn"
              disabled={submitting || selectedRows.length === 0}
            >
              {submitting ? "Đang gửi yêu cầu…" : "Gửi yêu cầu thuê trang phục"}
            </button>
          </form>
        </div>
      </div>
    </section>
  );
}
