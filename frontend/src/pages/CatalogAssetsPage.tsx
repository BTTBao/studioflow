import { useCallback, useEffect, useState, type FormEvent } from "react";
import type {
  CustomerItem,
  PhysicalAssetItem,
  ProductItem,
  StudioFlowClient,
  VariantItem,
} from "../api/client";
import { useI18n } from "../i18n";

interface CatalogAssetsPageProps {
  client: StudioFlowClient;
  permissions: string[];
}

export function CatalogAssetsPage({ client, permissions }: CatalogAssetsPageProps) {
  const { t, statusLabel } = useI18n();
  const [products, setProducts] = useState<ProductItem[]>([]);
  const [variants, setVariants] = useState<VariantItem[]>([]);
  const [assets, setAssets] = useState<PhysicalAssetItem[]>([]);
  const [customers, setCustomers] = useState<CustomerItem[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const [assetCode, setAssetCode] = useState("");
  const [sizeLabel, setSizeLabel] = useState("M");
  const [selectedVariantId, setSelectedVariantId] = useState("");
  const [customerName, setCustomerName] = useState("");
  const [customerPhone, setCustomerPhone] = useState("");

  const canWriteAssets = permissions.includes("rental.asset:write");
  const canWriteCustomers = permissions.includes("rental.customer:write");

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [prodRes, varRes, assetRes, custRes] = await Promise.all([
        client.listProducts(),
        client.listVariants(),
        client.listAssets(),
        client.listCustomers(),
      ]);
      setProducts(prodRes.items);
      setVariants(varRes.items);
      setAssets(assetRes.items);
      setCustomers(custRes.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load catalog & inventory.");
    } finally {
      setLoading(false);
    }
  }, [client]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  async function handleCreateAsset(e: FormEvent) {
    e.preventDefault();
    if (!assetCode.trim()) return;
    setError(null);
    try {
      await client.createAsset({
        assetCode: assetCode.trim(),
        variantId: selectedVariantId || null,
        sizeLabel: sizeLabel.trim() || null,
        conditionGrade: "good",
      });
      setAssetCode("");
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create asset.");
    }
  }

  async function handleCreateCustomer(e: FormEvent) {
    e.preventDefault();
    if (!customerName.trim() || !customerPhone.trim()) return;
    setError(null);
    try {
      await client.createCustomer({
        fullName: customerName.trim(),
        phone: customerPhone.trim(),
      });
      setCustomerName("");
      setCustomerPhone("");
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create customer.");
    }
  }

  const variantById = new Map(variants.map((v) => [v.id, v]));

  return (
    <section className="sf-grid">
      {error && <div className="sf-alert">{error}</div>}

      <div className="sf-card">
        <div className="sf-card-header">
          <h2>{t("physicalAssets")} ({assets.length})</h2>
          <button type="button" onClick={() => void loadData()} disabled={loading}>
            {t("refresh")}
          </button>
        </div>

        {canWriteAssets && (
          <form className="sf-inline-form" onSubmit={handleCreateAsset}>
            <input
              placeholder="Asset code (e.g. GOWN-001)"
              value={assetCode}
              onChange={(e) => setAssetCode(e.target.value)}
              required
            />
            <input
              placeholder="Size (S/M/L)"
              value={sizeLabel}
              onChange={(e) => setSizeLabel(e.target.value)}
            />
            <select
              value={selectedVariantId}
              onChange={(e) => setSelectedVariantId(e.target.value)}
            >
              <option value="">No variant linked</option>
              {variants.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.variantCode} ({v.sizeLabel} / {v.color})
                </option>
              ))}
            </select>
            <button type="submit">Add Physical Asset</button>
          </form>
        )}

        <div className="sf-table-wrap">
          <table className="sf-table">
            <thead>
              <tr>
                <th>{t("assetCode")}</th>
                <th>{t("size")}</th>
                <th>{t("condition")}</th>
                <th>{t("lifecycle")}</th>
                <th>{t("custody")}</th>
              </tr>
            </thead>
            <tbody>
              {assets.map((asset) => {
                const inheritedSize = asset.variantId
                  ? variantById.get(asset.variantId)?.sizeLabel ?? null
                  : null;
                const displaySize = asset.sizeLabel ?? inheritedSize ?? "—";
                return (
                  <tr key={asset.id} data-testid={`asset-row-${asset.assetCode}`}>
                    <td><code>{asset.assetCode}</code></td>
                    <td data-testid={`asset-size-${asset.assetCode}`}>{displaySize}</td>
                    <td>{statusLabel(asset.conditionGrade)}</td>
                    <td><span className="sf-badge">{statusLabel(asset.lifecycleStatus)}</span></td>
                    <td><span className="sf-badge sf-badge-alt">{statusLabel(asset.custodyStatus)}</span></td>
                  </tr>
                );
              })}
              {assets.length === 0 && (
                <tr>
                  <td colSpan={5} className="sf-muted">No physical assets yet.</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      <div className="sf-card">
        <h2>Catalog Products ({products.length}) & Variants ({variants.length})</h2>
        <ul className="sf-list">
          {products.map((p) => (
            <li key={p.id}>
              <strong>{p.name}</strong> <code>{p.sku}</code>
            </li>
          ))}
          {products.length === 0 && <li className="sf-muted">No catalog products yet.</li>}
        </ul>
      </div>

      <div className="sf-card">
        <h2>Customers ({customers.length})</h2>
        {canWriteCustomers && (
          <form className="sf-inline-form" onSubmit={handleCreateCustomer}>
            <input
              placeholder="Full name"
              value={customerName}
              onChange={(e) => setCustomerName(e.target.value)}
              required
            />
            <input
              placeholder="Phone"
              value={customerPhone}
              onChange={(e) => setCustomerPhone(e.target.value)}
              required
            />
            <button type="submit">Add Customer</button>
          </form>
        )}
        <ul className="sf-list">
          {customers.map((c) => (
            <li key={c.id}>
              <strong>{c.fullName}</strong> — {c.phone}
            </li>
          ))}
          {customers.length === 0 && <li className="sf-muted">No customers yet.</li>}
        </ul>
      </div>
    </section>
  );
}
