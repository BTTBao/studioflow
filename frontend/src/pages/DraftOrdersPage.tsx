import { useCallback, useEffect, useState, type FormEvent } from "react";
import type {
  CustomerItem,
  PhysicalAssetItem,
  RentalOrderDTO,
  StudioFlowClient,
} from "../api/client";

interface DraftOrdersPageProps {
  client: StudioFlowClient;
  permissions: string[];
}

export function DraftOrdersPage({ client, permissions }: DraftOrdersPageProps) {
  const [orders, setOrders] = useState<RentalOrderDTO[]>([]);
  const [customers, setCustomers] = useState<CustomerItem[]>([]);
  const [assets, setAssets] = useState<PhysicalAssetItem[]>([]);
  const [selectedOrderId, setSelectedOrderId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [customerId, setCustomerId] = useState("");
  const [orderCode, setOrderCode] = useState("");
  const [startsAt, setStartsAt] = useState("2027-02-01T09:00:00+07:00");
  const [endsAt, setEndsAt] = useState("2027-02-03T09:00:00+07:00");
  const [addAssetId, setAddAssetId] = useState("");
  const [priceSnapshot, setPriceSnapshot] = useState("");

  const canWriteOrders = permissions.includes("rental.order:write");
  const canConfirmOrders = permissions.includes("rental.order:confirm");
  const selectedOrder = orders.find((o) => o.id === selectedOrderId) ?? orders[0] ?? null;

  const loadAll = useCallback(async () => {
    setError(null);
    try {
      const [ordRes, custRes, assetRes] = await Promise.all([
        client.listOrders(),
        client.listCustomers(),
        client.listAssets(),
      ]);
      setOrders(ordRes.items);
      setCustomers(custRes.items);
      setAssets(assetRes.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load rental orders.");
    }
  }, [client]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  async function handleCreateDraft(e: FormEvent) {
    e.preventDefault();
    if (!customerId || !orderCode.trim()) return;
    setError(null);
    try {
      const created = await client.createDraftOrder({
        customerId,
        orderCode: orderCode.trim(),
        startsAt,
        endsAt,
      });
      setOrderCode("");
      setSelectedOrderId(created.id);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create draft order.");
    }
  }

  async function handleAddItem(e: FormEvent) {
    e.preventDefault();
    if (!selectedOrder || !addAssetId) return;
    setError(null);
    try {
      await client.addDraftOrderItem(selectedOrder.id, {
        expectedVersion: selectedOrder.version,
        assetId: addAssetId,
        unitPriceSnapshotAmount: priceSnapshot.trim() || null,
      });
      setAddAssetId("");
      setPriceSnapshot("");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to add item.");
    }
  }

  async function handleRemoveItem(itemId: string) {
    if (!selectedOrder) return;
    setError(null);
    try {
      await client.removeDraftOrderItem(selectedOrder.id, itemId, selectedOrder.version);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to remove item.");
    }
  }

  async function handleConfirmOrder() {
    if (!selectedOrder) return;
    setError(null);
    try {
      await client.confirmOrder(selectedOrder.id, selectedOrder.version);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Order confirmation blocked by policy.");
    }
  }

  return (
    <section className="sf-grid">
      {error && <div className="sf-alert">{error}</div>}

      <div className="sf-card">
        <h2>Draft Rental Orders ({orders.length})</h2>
        <p className="sf-muted">
          Draft orders do not reserve inventory. Order confirmation remains gated behind approved
          deposit/confirmation policy.
        </p>

        {canWriteOrders && (
          <form className="sf-inline-form" onSubmit={handleCreateDraft}>
            <select value={customerId} onChange={(e) => setCustomerId(e.target.value)} required>
              <option value="">Select customer...</option>
              {customers.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.fullName} ({c.phone})
                </option>
              ))}
            </select>
            <input
              placeholder="Order code (e.g. ORD-001)"
              value={orderCode}
              onChange={(e) => setOrderCode(e.target.value)}
              required
            />
            <input value={startsAt} onChange={(e) => setStartsAt(e.target.value)} required />
            <input value={endsAt} onChange={(e) => setEndsAt(e.target.value)} required />
            <button type="submit">Create Draft</button>
          </form>
        )}

        <div className="sf-table-wrap">
          <table className="sf-table">
            <thead>
              <tr>
                <th>Order Code</th>
                <th>Status</th>
                <th>Version</th>
                <th>Items</th>
                <th>Window</th>
              </tr>
            </thead>
            <tbody>
              {orders.map((order) => (
                <tr key={order.id} onClick={() => setSelectedOrderId(order.id)}>
                  <td><code>{order.orderCode}</code></td>
                  <td><span className="sf-badge">{order.status}</span></td>
                  <td>v{order.version}</td>
                  <td>{order.items.length}</td>
                  <td>{order.startsAt} → {order.endsAt}</td>
                </tr>
              ))}
              {orders.length === 0 && (
                <tr>
                  <td colSpan={5} className="sf-muted">No rental orders yet.</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      {selectedOrder && (
        <div className="sf-card">
          <div className="sf-card-header">
            <h3>
              Order Detail: <code>{selectedOrder.orderCode}</code> (v{selectedOrder.version})
            </h3>
            {canConfirmOrders && selectedOrder.status === "draft" && (
              <button
                type="button"
                data-testid="confirm-order-btn"
                onClick={() => void handleConfirmOrder()}
              >
                Confirm Order
              </button>
            )}
          </div>
          {canWriteOrders && selectedOrder.status === "draft" && (
            <form className="sf-inline-form" onSubmit={handleAddItem}>
              <select value={addAssetId} onChange={(e) => setAddAssetId(e.target.value)} required>
                <option value="">Select physical asset...</option>
                {assets.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.assetCode} ({a.lifecycleStatus})
                  </option>
                ))}
              </select>
              <input
                placeholder="Optional price snapshot (VND)"
                value={priceSnapshot}
                onChange={(e) => setPriceSnapshot(e.target.value)}
              />
              <button type="submit">Add Item</button>
            </form>
          )}
          <ul className="sf-list">
            {selectedOrder.items.map((item) => (
              <li key={item.id}>
                Asset <code>{item.assetId.slice(0, 8)}</code> —{" "}
                <span className="sf-badge">{item.status}</span>
                {item.unitPriceSnapshotAmount && (
                  <> ({item.unitPriceSnapshotAmount} {item.priceSnapshotCurrency})</>
                )}{" "}
                {canWriteOrders && selectedOrder.status === "draft" && (
                  <button type="button" onClick={() => void handleRemoveItem(item.id)}>
                    Remove
                  </button>
                )}
              </li>
            ))}
            {selectedOrder.items.length === 0 && (
              <li className="sf-muted">No items on this draft order.</li>
            )}
          </ul>
        </div>
      )}
    </section>
  );
}
