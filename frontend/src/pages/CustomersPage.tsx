import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import type {
  CustomerItem,
  PhotoAlbumDTO,
  ServiceBookingDTO,
  StudioFlowClient,
} from "../api/client";
import { useI18n } from "../i18n";

interface CustomersPageProps {
  client: StudioFlowClient;
  permissions: string[];
  onStartBookingForCustomer: (customerId: string) => void;
}

export function CustomersPage({
  client,
  permissions,
  onStartBookingForCustomer,
}: CustomersPageProps) {
  const { t } = useI18n();
  const canCreate = permissions.includes("rental.customer:write");
  const canBook = permissions.includes("studio.service_booking:manage");
  const canReadBookings = permissions.includes("studio.service_booking:read");
  const canReadAlbums = permissions.includes("photo.album:read");

  const [customers, setCustomers] = useState<CustomerItem[]>([]);
  const [bookings, setBookings] = useState<ServiceBookingDTO[]>([]);
  const [albums, setAlbums] = useState<PhotoAlbumDTO[]>([]);
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [fullName, setFullName] = useState("");
  const [phone, setPhone] = useState("");
  const [email, setEmail] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [custRes, bookingRes, albumRes] = await Promise.all([
        client.listCustomers(50, 0),
        canReadBookings
          ? client.listServiceBookings({ limit: 50, offset: 0 })
          : Promise.resolve({ items: [], total: 0, limit: 50, offset: 0 }),
        canReadAlbums
          ? client.listPhotoAlbums(50, 0)
          : Promise.resolve({ items: [], total: 0, limit: 50, offset: 0 }),
      ]);
      setCustomers(custRes.items);
      setBookings(bookingRes.items);
      setAlbums(albumRes.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể tải danh sách khách hàng.");
    } finally {
      setLoading(false);
    }
  }, [canReadAlbums, canReadBookings, client]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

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
      setNotice(`${t("custCreatedPrefix")} ${created.fullName}.`);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể tạo khách hàng mới.");
    } finally {
      setSubmitting(false);
    }
  }

  const bookingCountByCust = useMemo(() => {
    const counts = new Map<string, number>();
    for (const b of bookings) {
      counts.set(b.customerId, (counts.get(b.customerId) ?? 0) + 1);
    }
    return counts;
  }, [bookings]);

  const albumCountByCust = useMemo(() => {
    const counts = new Map<string, number>();
    for (const a of albums) {
      counts.set(a.customerId, (counts.get(a.customerId) ?? 0) + 1);
    }
    return counts;
  }, [albums]);

  const filteredCustomers = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return customers;
    return customers.filter(
      (c) =>
        c.fullName.toLowerCase().includes(q) ||
        c.phone.toLowerCase().includes(q) ||
        (c.email ?? "").toLowerCase().includes(q),
    );
  }, [customers, search]);

  return (
    <section className="sf-stack" data-testid="customers-page">
      <div className="sf-card">
        <div className="sf-card-header">
          <div>
            <h2>{t("custDirectoryTitle")} ({customers.length})</h2>
            <p className="sf-muted">{t("custDirectorySubtitle")}</p>
          </div>
          <button type="button" onClick={() => void loadData()} disabled={loading}>
            {t("refresh")}
          </button>
        </div>

        {error && (
          <div className="sf-alert" role="alert" data-testid="customers-error">
            {error}
          </div>
        )}
        {notice && (
          <div className="sf-notice" role="status" data-testid="customers-notice">
            {notice}
          </div>
        )}

        {canCreate && (
          <form
            className="sf-inline-form"
            style={{ marginTop: "0.75rem" }}
            onSubmit={(e) => void handleCreateCustomer(e)}
            data-testid="create-customer-form"
          >
            <input
              type="text"
              data-testid="customer-name-input"
              placeholder={t("custNamePlaceholder")}
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              required
            />
            <input
              type="tel"
              data-testid="customer-phone-input"
              placeholder={t("custPhonePlaceholder")}
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              required
            />
            <input
              type="email"
              data-testid="customer-email-input"
              placeholder={t("custEmailPlaceholder")}
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
            <button type="submit" data-testid="customer-create-btn" disabled={submitting}>
              {submitting ? "..." : t("custAddBtn")}
            </button>
          </form>
        )}
      </div>

      <div className="sf-card">
        <div className="sf-card-header">
          <h3>{t("custListHeading")}</h3>
          <input
            type="search"
            data-testid="customer-search-input"
            placeholder={t("custSearchPlaceholder")}
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            style={{ maxWidth: "280px" }}
          />
        </div>

        {loading && customers.length === 0 ? (
          <p className="sf-muted">{t("loadingMetrics")}</p>
        ) : filteredCustomers.length === 0 ? (
          <p className="sf-muted">{t("custEmpty")}</p>
        ) : (
          <div className="sf-table-wrap">
            <table className="sf-table" data-testid="customers-table">
              <thead>
                <tr>
                  <th>{t("custColName")}</th>
                  <th>{t("custColPhone")}</th>
                  <th>{t("custColEmail")}</th>
                  <th>{t("custColBookings")}</th>
                  <th>{t("custColAlbums")}</th>
                  {canBook && <th>{t("custColAction")}</th>}
                </tr>
              </thead>
              <tbody>
                {filteredCustomers.map((c) => (
                  <tr key={c.id} data-testid={`customer-row-${c.phone}`}>
                    <td>
                      <strong>{c.fullName}</strong>
                    </td>
                    <td>{c.phone}</td>
                    <td>{c.email ?? "—"}</td>
                    <td>{bookingCountByCust.get(c.id) ?? 0}</td>
                    <td>{albumCountByCust.get(c.id) ?? 0}</td>
                    {canBook && (
                      <td>
                        <button
                          type="button"
                          data-testid={`customer-book-btn-${c.phone}`}
                          onClick={() => onStartBookingForCustomer(c.id)}
                        >
                          {t("custBookShootBtn")}
                        </button>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </section>
  );
}
