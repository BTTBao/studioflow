import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import type {
  CustomerItem,
  PhotoAlbumDTO,
  ServiceBookingDTO,
  StudioFlowClient,
} from "../api/client";
import {
  AlertBanner,
  Button,
  Card,
  EmptyState,
  SectionHeader,
  SkeletonLines,
  StatusBadge,
  statusTone,
} from "../components/ui/Primitives";
import { useI18n } from "../i18n";
import { formatTenantDisplayDateTime } from "../utils/dates";

interface CustomersPageProps {
  client: StudioFlowClient;
  permissions: string[];
  onStartBookingForCustomer: (customerId: string) => void;
}

const PAGE_SIZE = 50;

export function CustomersPage({
  client,
  permissions,
  onStartBookingForCustomer,
}: CustomersPageProps) {
  const { locale, t, statusLabel } = useI18n();
  const canCreate = permissions.includes("rental.customer:write");
  const canBook = permissions.includes("studio.service_booking:manage");
  const canReadBookings = permissions.includes("studio.service_booking:read");
  const canReadAlbums = permissions.includes("photo.album:read");

  const [customers, setCustomers] = useState<CustomerItem[]>([]);
  const [totalCustomers, setTotalCustomers] = useState(0);
  const [bookings, setBookings] = useState<ServiceBookingDTO[]>([]);
  const [albums, setAlbums] = useState<PhotoAlbumDTO[]>([]);
  const [selectedCustomerId, setSelectedCustomerId] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [searching, setSearching] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const searchAbortRef = useRef<AbortController | null>(null);
  const searchReqSeqRef = useRef(0);

  const [fullName, setFullName] = useState("");
  const [phone, setPhone] = useState("");
  const [email, setEmail] = useState("");
  const [submitting, setSubmitting] = useState(false);

  // Debounce server-side customer search (250ms)
  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedSearch(search.trim());
    }, 250);
    return () => window.clearTimeout(timer);
  }, [search]);

  const loadAuxiliaryCounts = useCallback(async () => {
    try {
      const [bookingRes, albumRes] = await Promise.all([
        canReadBookings
          ? client.listServiceBookings({ limit: 50, offset: 0 })
          : Promise.resolve({ items: [], total: 0, limit: 50, offset: 0 }),
        canReadAlbums
          ? client.listPhotoAlbums(50, 0)
          : Promise.resolve({ items: [], total: 0, limit: 50, offset: 0 }),
      ]);
      setBookings(bookingRes.items);
      setAlbums(albumRes.items);
    } catch {
      // Auxiliary counts are non-blocking for customer directory search
    }
  }, [canReadAlbums, canReadBookings, client]);

  const loadCustomersPage = useCallback(
    async (queryText: string) => {
      searchAbortRef.current?.abort();
      const controller = new AbortController();
      searchAbortRef.current = controller;
      const reqSeq = ++searchReqSeqRef.current;

      setSearching(true);
      setError(null);
      try {
        const custRes = await client.listCustomers(
          PAGE_SIZE,
          0,
          queryText || undefined,
          controller.signal,
        );
        if (controller.signal.aborted || reqSeq !== searchReqSeqRef.current) return;
        setCustomers(custRes.items);
        setTotalCustomers(custRes.total);
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") return;
        if (reqSeq === searchReqSeqRef.current) {
          setError(err instanceof Error ? err.message : "Không thể tải danh sách khách hàng.");
        }
      } finally {
        if (!controller.signal.aborted && reqSeq === searchReqSeqRef.current) {
          setLoading(false);
          setSearching(false);
        }
      }
    },
    [client],
  );

  const loadData = useCallback(async () => {
    await Promise.all([loadCustomersPage(debouncedSearch), loadAuxiliaryCounts()]);
  }, [debouncedSearch, loadAuxiliaryCounts, loadCustomersPage]);

  useEffect(() => {
    void loadAuxiliaryCounts();
  }, [loadAuxiliaryCounts]);

  useEffect(() => {
    void loadCustomersPage(debouncedSearch);
    return () => {
      searchAbortRef.current?.abort();
    };
  }, [debouncedSearch, loadCustomersPage]);

  async function handleLoadMore() {
    setLoadingMore(true);
    setError(null);
    try {
      const next = await client.listCustomers(
        PAGE_SIZE,
        customers.length,
        debouncedSearch || undefined,
      );
      setCustomers((prev) => {
        const seen = new Set(prev.map((c) => c.id));
        const merged = [...prev];
        for (const item of next.items) {
          if (!seen.has(item.id)) merged.push(item);
        }
        return merged;
      });
      setTotalCustomers(next.total);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể tải thêm khách hàng.");
    } finally {
      setLoadingMore(false);
    }
  }

  async function handleCreateCustomer(e: FormEvent) {
    e.preventDefault();
    if (!fullName.trim() || !phone.trim()) return;
    setSubmitting(true);
    setError(null);
    setNotice(null);
    try {
      const created = await client.createCustomer({
        fullName: fullName.trim(),
        phone: phone.trim(),
        email: email.trim() || undefined,
      });
      setFullName("");
      setPhone("");
      setEmail("");
      setSelectedCustomerId(created.id);
      setNotice(`${t("custCreatedPrefix")} ${created.fullName}.`);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể tạo khách hàng mới.");
    } finally {
      setSubmitting(false);
    }
  }

  const bookingsByCust = useMemo(() => {
    const map = new Map<string, ServiceBookingDTO[]>();
    for (const b of bookings) {
      const arr = map.get(b.customerId) ?? [];
      arr.push(b);
      map.set(b.customerId, arr);
    }
    return map;
  }, [bookings]);

  const albumsByCust = useMemo(() => {
    const map = new Map<string, PhotoAlbumDTO[]>();
    for (const a of albums) {
      const arr = map.get(a.customerId) ?? [];
      arr.push(a);
      map.set(a.customerId, arr);
    }
    return map;
  }, [albums]);

  const selectedCustomer = useMemo(
    () => customers.find((c) => c.id === selectedCustomerId) ?? null,
    [customers, selectedCustomerId],
  );

  const hasMoreCustomers = customers.length < totalCustomers;

  return (
    <section className="sf-stack" data-testid="customers-page">
      <header className="sf-compact-page-bar">
        <div className="sf-cal-heading-row">
          <h2>{t("custDirectoryTitle")}</h2>
          <span className="sf-count-pill">{totalCustomers}</span>
        </div>
        <div className="sf-compact-page-actions">
          <Button
            variant="ghost"
            size="sm"
            icon="refresh"
            onClick={() => void loadData()}
            disabled={loading}
          >
            {t("refresh")}
          </Button>
        </div>
      </header>

      {error && (
        <AlertBanner
          tone="danger"
          message={error}
          testId="customers-error"
          action={
            <Button variant="secondary" size="sm" onClick={() => void loadData()}>
              {t("todayRetry")}
            </Button>
          }
        />
      )}
      {notice && <AlertBanner tone="success" message={notice} testId="customers-notice" />}

      {canCreate && (
        <Card>
          <SectionHeader
            title={locale === "vi" ? "Thêm khách hàng mới" : "Add New Customer"}
          />
          <form
            className="sf-customer-create-grid"
            onSubmit={(e) => void handleCreateCustomer(e)}
            data-testid="create-customer-form"
          >
            <label>
              <span>
                {locale === "vi" ? "Họ và tên" : "Full name"}{" "}
                <span className="sf-req" aria-hidden="true">*</span>
              </span>
              <input
                type="text"
                name="customerFullName"
                autoComplete="name"
                data-testid="customer-name-input"
                placeholder="VD: Phạm Ngọc Mai…"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                required
              />
            </label>
            <label>
              <span>
                {locale === "vi" ? "Số điện thoại" : "Phone number"}{" "}
                <span className="sf-req" aria-hidden="true">*</span>
              </span>
              <input
                type="tel"
                name="customerPhone"
                autoComplete="tel"
                spellCheck={false}
                data-testid="customer-phone-input"
                placeholder="VD: 0909123456…"
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                required
              />
            </label>
            <label>
              {locale === "vi" ? "Email (tùy chọn)" : "Email (optional)"}
              <input
                type="email"
                name="customerEmail"
                autoComplete="email"
                spellCheck={false}
                data-testid="customer-email-input"
                placeholder="VD: khachhang@example.vn…"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            </label>
            <Button
              type="submit"
              variant="primary"
              icon="plus"
              data-testid="customer-create-btn"
              disabled={submitting}
            >
              {submitting
                ? locale === "vi"
                  ? "Đang lưu…"
                  : "Saving…"
                : locale === "vi"
                  ? "Thêm khách hàng"
                  : "Add Customer"}
            </Button>
          </form>
        </Card>
      )}

      {/* List + Optional Customer Detail Split */}
      <div className={selectedCustomer ? "sf-today-grid" : "sf-stack"}>
        <Card>
          <SectionHeader
            title={t("custListHeading")}
            count={totalCustomers}
            subtitle={
              debouncedSearch
                ? locale === "vi"
                  ? `Tìm thấy ${totalCustomers} khách hàng trên toàn studio khớp "${debouncedSearch}".`
                  : `Found ${totalCustomers} matching customer(s) across the studio for "${debouncedSearch}".`
                : hasMoreCustomers
                  ? locale === "vi"
                    ? `Đang hiển thị ${customers.length} / ${totalCustomers} khách hàng (tìm kiếm áp dụng trên toàn bộ danh sách).`
                    : `Showing ${customers.length} of ${totalCustomers} customers (search queries all records).`
                  : undefined
            }
          />

          <div className="sf-search-field">
            <label>
              <span>
                {locale === "vi"
                  ? "Tìm khách hàng theo tên (có/không dấu), SĐT hoặc email"
                  : "Search all customers by name, phone, or email"}
              </span>
              <input
                type="search"
                name="customerSearch"
                maxLength={100}
                data-testid="customer-search-input"
                placeholder={t("custSearchPlaceholder")}
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            </label>
            {searching && (
              <span
                className="sf-muted"
                style={{ fontSize: "var(--sf-text-xs)" }}
                aria-live="polite"
                data-testid="customer-searching-indicator"
              >
                {locale === "vi" ? "Đang tìm khách hàng…" : "Searching customers…"}
              </span>
            )}
          </div>

          {loading && customers.length === 0 ? (
            <SkeletonLines rows={3} label={t("loadingMetrics")} />
          ) : customers.length === 0 ? (
            <EmptyState
              icon="users"
              title={
                debouncedSearch
                  ? locale === "vi"
                    ? `Không tìm thấy khách hàng khớp "${debouncedSearch}"`
                    : `No customers found for "${debouncedSearch}"`
                  : t("custEmpty")
              }
              description={
                debouncedSearch
                  ? locale === "vi"
                    ? "Thử tìm bằng họ tên không dấu, 4–6 số cuối điện thoại hoặc địa chỉ email."
                    : "Try searching by name, last digits of phone number, or email."
                  : undefined
              }
              action={
                search.trim() ? (
                  <Button
                    variant="secondary"
                    size="sm"
                    data-testid="customer-clear-search-btn"
                    onClick={() => setSearch("")}
                  >
                    {locale === "vi" ? "Xóa từ khóa tìm kiếm" : "Clear search"}
                  </Button>
                ) : undefined
              }
            />
          ) : (
            <div className="sf-table-wrap">
              <table className="sf-table" data-testid="customers-table">
                <thead>
                  <tr>
                    <th>{t("custColName")}</th>
                    <th>{t("custColPhone")}</th>
                    <th className="sf-hide-xs">{t("custColEmail")}</th>
                    <th className="sf-hide-xs">{t("custColBookings")}</th>
                    <th className="sf-hide-xs">{t("custColAlbums")}</th>
                    <th>{t("custColAction")}</th>
                  </tr>
                </thead>
                <tbody>
                  {customers.map((c) => {
                    const bCount = bookingsByCust.get(c.id)?.length ?? 0;
                    const aCount = albumsByCust.get(c.id)?.length ?? 0;
                    const isSelected = selectedCustomerId === c.id;
                    return (
                      <tr
                        key={c.id}
                        className={isSelected ? "sf-row-selected" : undefined}
                        data-testid={`customer-row-${c.phone}`}
                      >
                        <td>
                          <strong>{c.fullName}</strong>
                        </td>
                        <td className="sf-num">{c.phone}</td>
                        <td className="sf-muted sf-hide-xs">{c.email ?? "—"}</td>
                        <td className="sf-num sf-hide-xs">{bCount}</td>
                        <td className="sf-num sf-hide-xs">{aCount}</td>
                        <td>
                          <div className="sf-row" style={{ gap: "0.4rem" }}>
                            <Button
                              variant="ghost"
                              size="sm"
                              onClick={() =>
                                setSelectedCustomerId((prev) => (prev === c.id ? null : c.id))
                              }
                            >
                              {isSelected
                                ? locale === "vi"
                                  ? "Đóng"
                                  : "Close"
                                : locale === "vi"
                                  ? "Hồ sơ"
                                  : "Profile"}
                            </Button>
                            {canBook && (
                              <Button
                                variant="secondary"
                                size="sm"
                                icon="calendar"
                                data-testid={`customer-book-btn-${c.phone}`}
                                onClick={() => onStartBookingForCustomer(c.id)}
                              >
                                {locale === "vi" ? "Đặt lịch chụp" : "Book Shoot"}
                              </Button>
                            )}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}

          {hasMoreCustomers && (
            <div style={{ marginTop: "0.9rem" }}>
              <Button
                variant="secondary"
                size="sm"
                onClick={() => void handleLoadMore()}
                disabled={loadingMore}
              >
                {loadingMore
                  ? locale === "vi"
                    ? "Đang tải thêm…"
                    : "Loading more…"
                  : locale === "vi"
                    ? `Tải thêm (${totalCustomers - customers.length} còn lại)`
                    : `Load more (${totalCustomers - customers.length} remaining)`}
              </Button>
            </div>
          )}
        </Card>

        {selectedCustomer && (
          <Card data-testid="customer-detail-panel">
            <SectionHeader
              title={selectedCustomer.fullName}
              subtitle={`${selectedCustomer.phone}${selectedCustomer.email ? ` · ${selectedCustomer.email}` : ""}`}
              action={
                <Button
                  variant="ghost"
                  size="sm"
                  icon="close"
                  aria-label={locale === "vi" ? "Đóng hồ sơ" : "Close profile"}
                  onClick={() => setSelectedCustomerId(null)}
                >
                  {locale === "vi" ? "Đóng" : "Close"}
                </Button>
              }
            />

            <div className="sf-stack" style={{ gap: "0.9rem" }}>
              {canBook && (
                <div>
                  <Button
                    variant="primary"
                    size="sm"
                    icon="plus"
                    onClick={() => onStartBookingForCustomer(selectedCustomer.id)}
                  >
                    {locale === "vi" ? "Tạo lịch chụp cho khách này" : "Book shoot for customer"}
                  </Button>
                </div>
              )}

              <div>
                <h4 className="sf-group-heading">
                  <span>{locale === "vi" ? "Lịch chụp gần đây" : "Recent Bookings"}</span>{" "}
                  <span className="sf-count-pill">
                    {bookingsByCust.get(selectedCustomer.id)?.length ?? 0}
                  </span>
                </h4>
                {(bookingsByCust.get(selectedCustomer.id)?.length ?? 0) === 0 ? (
                  <p className="sf-muted" style={{ fontSize: "var(--sf-text-xs)" }}>
                    {locale === "vi" ? "Chưa có lịch chụp." : "No bookings yet."}
                  </p>
                ) : (
                  <ul className="sf-ed-list">
                    {(bookingsByCust.get(selectedCustomer.id) ?? []).slice(0, 5).map((b) => (
                      <li key={b.id} className="sf-ed-row">
                        <div className="sf-ed-row-main">
                          <div className="sf-schedule-title-line">
                            <span className="sf-schedule-code" translate="no">
                              {b.bookingCode}
                            </span>
                            <StatusBadge tone={statusTone(b.status)}>
                              {statusLabel(b.status)}
                            </StatusBadge>
                          </div>
                          <span className="sf-attention-detail">
                            {b.packageSnapshot.packageName} ·{" "}
                            {formatTenantDisplayDateTime(b.createdAt)}
                          </span>
                        </div>
                      </li>
                    ))}
                  </ul>
                )}
              </div>

              <div>
                <h4 className="sf-group-heading">
                  <span>{locale === "vi" ? "Album giao ảnh" : "Photo Albums"}</span>{" "}
                  <span className="sf-count-pill">
                    {albumsByCust.get(selectedCustomer.id)?.length ?? 0}
                  </span>
                </h4>
                {(albumsByCust.get(selectedCustomer.id)?.length ?? 0) === 0 ? (
                  <p className="sf-muted" style={{ fontSize: "var(--sf-text-xs)" }}>
                    {locale === "vi" ? "Chưa có album ảnh." : "No photo albums yet."}
                  </p>
                ) : (
                  <ul className="sf-ed-list">
                    {(albumsByCust.get(selectedCustomer.id) ?? []).slice(0, 5).map((alb) => (
                      <li key={alb.id} className="sf-ed-row">
                        <div className="sf-ed-row-main">
                          <div className="sf-schedule-title-line">
                            <strong>{alb.title}</strong>
                            <StatusBadge tone={statusTone(alb.status)}>
                              {statusLabel(alb.status)}
                            </StatusBadge>
                          </div>
                          <span className="sf-attention-detail sf-num">
                            {alb.assetCount} {t("portalPhotosCount")}
                          </span>
                        </div>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
          </Card>
        )}
      </div>
    </section>
  );
}
