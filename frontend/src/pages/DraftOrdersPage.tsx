import { useCallback, useEffect, useState, type FormEvent } from "react";
import type {
  ConfirmationEligibilityDTO,
  CustomerItem,
  OrderQuoteAcceptanceDTO,
  OrderQuoteDTO,
  OrderReturnOutcomeDTO,
  PhysicalAssetItem,
  RentalOrderDTO,
  StudioFlowClient,
} from "../api/client";
import { formatTenantVnIso } from "../utils/dates";

interface DraftOrdersPageProps {
  client: StudioFlowClient;
  permissions: string[];
}

function formatVnd(amount: number): string {
  return `${amount.toLocaleString("en-US")} VND`;
}

export function DraftOrdersPage({ client, permissions }: DraftOrdersPageProps) {
  const [orders, setOrders] = useState<RentalOrderDTO[]>([]);
  const [customers, setCustomers] = useState<CustomerItem[]>([]);
  const [assets, setAssets] = useState<PhysicalAssetItem[]>([]);
  const [selectedOrderId, setSelectedOrderId] = useState<string | null>(null);
  const [quotes, setQuotes] = useState<OrderQuoteDTO[]>([]);
  const [eligibility, setEligibility] = useState<ConfirmationEligibilityDTO | null>(null);
  const [lastReturnOutcome, setLastReturnOutcome] = useState<OrderReturnOutcomeDTO | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [customerId, setCustomerId] = useState("");
  const [orderCode, setOrderCode] = useState("");
  const [startsAt, setStartsAt] = useState(() => formatTenantVnIso(1, 9, 0));
  const [endsAt, setEndsAt] = useState(() => formatTenantVnIso(3, 9, 0));
  const [addAssetId, setAddAssetId] = useState("");
  const [priceSnapshot, setPriceSnapshot] = useState("");

  // Quote acceptance inputs
  const [acceptCustomerName, setAcceptCustomerName] = useState("");
  const [acceptMethod, setAcceptMethod] =
    useState<OrderQuoteAcceptanceDTO["acceptanceMethod"]>("in_studio_signature");
  const [acceptEvidence, setAcceptEvidence] = useState("");

  // Partial return checklist state
  const [selectedReturnIds, setSelectedReturnIds] = useState<string[]>([]);
  const [returnCondition, setReturnCondition] = useState<
    "excellent" | "good" | "fair" | "damaged" | "lost"
  >("good");
  const [returnNotes, setReturnNotes] = useState("Inspected at studio counter");

  const canWriteOrders = permissions.includes("rental.order:write");
  const canConfirmOrders = permissions.includes("rental.order:confirm");
  const canManageCustody = permissions.includes("rental.custody:manage");

  const selectedOrder = orders.find((o) => o.id === selectedOrderId) ?? orders[0] ?? null;
  const activeQuote = quotes.find((q) => q.status === "active") ?? null;
  const acceptedQuote = quotes.find((q) => q.status === "accepted") ?? null;
  const checkedOutItems =
    selectedOrder?.items.filter((i) => i.status === "checked_out") ?? [];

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

  const loadOrderWorkflowDetails = useCallback(
    async (orderId: string) => {
      try {
        const [qList, elig] = await Promise.all([
          client.listOrderQuotes(orderId),
          client.getConfirmationEligibility(orderId),
        ]);
        setQuotes(qList);
        setEligibility(elig);
      } catch {
        setQuotes([]);
        setEligibility(null);
      }
    },
    [client],
  );

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  useEffect(() => {
    if (!selectedOrder) {
      setQuotes([]);
      setEligibility(null);
      return;
    }
    setSelectedReturnIds([]);
    void loadOrderWorkflowDetails(selectedOrder.id);
  }, [selectedOrder?.id, selectedOrder?.version, loadOrderWorkflowDetails]);

  async function handleCreateDraft(e: FormEvent) {
    e.preventDefault();
    if (!customerId || !orderCode.trim()) return;
    setError(null);
    setNotice(null);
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
    setNotice(null);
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
    setNotice(null);
    try {
      await client.removeDraftOrderItem(selectedOrder.id, itemId, selectedOrder.version);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to remove item.");
    }
  }

  async function handleGenerateQuote() {
    if (!selectedOrder) return;
    setError(null);
    setNotice(null);
    try {
      const q = await client.generateOrderQuote(selectedOrder.id, { expiresInHours: 48 });
      setNotice(`Generated immutable quote v${q.quoteVersion} (${formatVnd(q.rentalChargeVnd)}).`);
      await loadOrderWorkflowDetails(selectedOrder.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to generate order quote.");
    }
  }

  async function handleAcceptQuote(e: FormEvent) {
    e.preventDefault();
    if (!selectedOrder || !activeQuote) return;
    setError(null);
    setNotice(null);
    try {
      await client.acceptOrderQuote(selectedOrder.id, activeQuote.id, {
        acceptedByCustomerName: acceptCustomerName.trim(),
        acceptanceMethod: acceptMethod,
        evidenceReference: acceptEvidence.trim(),
        expectedPolicyVersionId: activeQuote.policyVersionId,
        expectedQuoteHash: activeQuote.quoteHash,
      });
      setAcceptCustomerName("");
      setAcceptEvidence("");
      setNotice("Customer terms acceptance recorded (does not claim payment received).");
      await loadAll();
      await loadOrderWorkflowDetails(selectedOrder.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to accept quote.");
    }
  }

  async function handleConfirmOrder() {
    if (!selectedOrder) return;
    setError(null);
    setNotice(null);
    try {
      await client.confirmOrder(selectedOrder.id, selectedOrder.version);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Order confirmation blocked by policy.");
    }
  }

  async function handleConfirmSandbox() {
    if (!selectedOrder) return;
    setError(null);
    setNotice(null);
    try {
      const idemKey = `sbx-confirm-${selectedOrder.id}-v${selectedOrder.version}`;
      await client.confirmOrderSandbox(selectedOrder.id, selectedOrder.version, idemKey);
      setNotice("Order confirmed in controlled sandbox mode (atomic reservations created).");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sandbox confirmation failed.");
    }
  }

  async function handleWholeOrderHandover() {
    if (!selectedOrder) return;
    setError(null);
    setNotice(null);
    try {
      const idemKey = `handover-${selectedOrder.id}-v${selectedOrder.version}`;
      await client.handoverWholeOrder(
        selectedOrder.id,
        "Whole-order handover via operations console",
        idemKey,
      );
      setNotice("Whole-order handover completed; all items are now checked out.");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Whole-order handover failed.");
    }
  }

  function toggleReturnSelection(itemId: string) {
    setSelectedReturnIds((prev) =>
      prev.includes(itemId) ? prev.filter((id) => id !== itemId) : [...prev, itemId],
    );
  }

  async function handleRecordPartialReturn(e: FormEvent) {
    e.preventDefault();
    if (!selectedOrder || selectedReturnIds.length === 0) return;
    setError(null);
    setNotice(null);
    try {
      const idemKey = `return-${selectedOrder.id}-v${selectedOrder.version}-${selectedReturnIds.join("-")}`;
      const outcome = await client.recordOrderReturns(
        selectedOrder.id,
        {
          cleaningDurationHours: 24,
          items: selectedReturnIds.map((itemId) => ({
            orderItemId: itemId,
            inspectionCondition: returnCondition,
            inspectionNotes: returnNotes.trim(),
          })),
        },
        idemKey,
      );
      setLastReturnOutcome(outcome);
      setSelectedReturnIds([]);
      setNotice(
        `Recorded return for ${outcome.returnedItems.length} item(s). ` +
          `Order status: ${outcome.order.status} (outstanding: ${outcome.outstandingItemCount}; ` +
          `financial settlement: ${outcome.order.financialSettlementStatus ?? "pending_settlement"}).`,
      );
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to record return.");
    }
  }

  return (
    <section className="sf-grid">
      {error && (
        <div className="sf-alert" role="alert">
          {error}
        </div>
      )}
      {notice && (
        <div className="sf-notice" role="status" data-testid="order-notice">
          {notice}
        </div>
      )}

      <div className="sf-card">
        <h2>Draft Rental Orders ({orders.length})</h2>
        <p className="sf-muted">
          Draft orders do not reserve inventory. Order confirmation remains gated behind approved
          deposit/confirmation policy. Operational return is tracked separately from financial
          settlement.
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
                <th>Operational Status</th>
                <th>Financial Status</th>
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
                  <td>
                    <span className="sf-badge sf-badge-alt">
                      {order.financialSettlementStatus ?? "pending_settlement"}
                    </span>
                  </td>
                  <td>v{order.version}</td>
                  <td>{order.items.length}</td>
                  <td>{order.startsAt} → {order.endsAt}</td>
                </tr>
              ))}
              {orders.length === 0 && (
                <tr>
                  <td colSpan={6} className="sf-muted">No rental orders yet.</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      {selectedOrder && (
        <div className="sf-card" data-testid="order-detail-card">
          <div className="sf-card-header">
            <div>
              <h3>
                Order Detail: <code>{selectedOrder.orderCode}</code> (v{selectedOrder.version})
              </h3>
              <div className="sf-state-group">
                <span className="sf-badge" data-testid="order-operational-status">
                  {selectedOrder.status}
                </span>
                <span className="sf-badge sf-badge-alt" data-testid="order-financial-status">
                  {selectedOrder.financialSettlementStatus ?? "pending_settlement"}
                </span>
              </div>
            </div>
            <div className="sf-inline-form" style={{ marginBottom: 0 }}>
              {canConfirmOrders && selectedOrder.status === "draft" && (
                <button
                  type="button"
                  data-testid="confirm-order-btn"
                  onClick={() => void handleConfirmOrder()}
                >
                  Confirm Order
                </button>
              )}
              {canConfirmOrders &&
                selectedOrder.status === "draft" &&
                eligibility?.sandboxConfirmationEnabled && (
                  <button
                    type="button"
                    data-testid="confirm-sandbox-btn"
                    disabled={!eligibility.eligibleForSandboxConfirmation}
                    onClick={() => void handleConfirmSandbox()}
                  >
                    Confirm (Sandbox Mode)
                  </button>
                )}
              {canManageCustody && selectedOrder.status === "confirmed" && (
                <button
                  type="button"
                  data-testid="whole-order-handover-btn"
                  onClick={() => void handleWholeOrderHandover()}
                >
                  Hand Over Whole Order
                </button>
              )}
            </div>
          </div>

          {eligibility && selectedOrder.status === "draft" && (
            <div className="sf-muted" data-testid="confirmation-eligibility">
              Confirmation Eligibility:{" "}
              {eligibility.blockers.length === 0
                ? "Ready"
                : `Blockers: ${eligibility.blockers.join(", ")}`}
            </div>
          )}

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
            {selectedOrder.items.map((item) => {
              const assetObj = assets.find((a) => a.id === item.assetId);
              return (
                <li key={item.id}>
                  Asset <code>{assetObj?.assetCode ?? item.assetId.slice(0, 8)}</code> —{" "}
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
              );
            })}
            {selectedOrder.items.length === 0 && (
              <li className="sf-muted">No items on this draft order.</li>
            )}
          </ul>

          {/* Quote & Terms Acceptance Section */}
          {selectedOrder.status === "draft" && selectedOrder.items.length > 0 && (
            <div style={{ marginTop: "1rem", borderTop: "1px solid var(--sf-border)", paddingTop: "0.75rem" }}>
              <div className="sf-card-header">
                <h4>Quote &amp; Terms Acceptance</h4>
                {canWriteOrders && (
                  <button
                    type="button"
                    data-testid="generate-quote-btn"
                    onClick={() => void handleGenerateQuote()}
                  >
                    Generate Quote
                  </button>
                )}
              </div>

              {acceptedQuote && (
                <div className="sf-notice" data-testid="accepted-quote-banner">
                  Accepted Quote v{acceptedQuote.quoteVersion}: Rental{" "}
                  <strong>{formatVnd(acceptedQuote.rentalChargeVnd)}</strong> · Reservation Deposit{" "}
                  <strong>{formatVnd(acceptedQuote.reservationDepositVnd)}</strong> · Security
                  Deposit <strong>{formatVnd(acceptedQuote.refundableSecurityDepositVnd)}</strong>{" "}
                  (Accepted by {acceptedQuote.acceptance?.acceptedByCustomerName} via{" "}
                  {acceptedQuote.acceptance?.acceptanceMethod}; payment received: NO).
                </div>
              )}

              {activeQuote && (
                <div data-testid="active-quote-panel">
                  <p>
                    Active Quote <code>v{activeQuote.quoteVersion}</code> · Rental:{" "}
                    <strong>{formatVnd(activeQuote.rentalChargeVnd)}</strong> · Res. Deposit:{" "}
                    <strong>{formatVnd(activeQuote.reservationDepositVnd)}</strong> · Sec. Deposit:{" "}
                    <strong>{formatVnd(activeQuote.refundableSecurityDepositVnd)}</strong> (Not a
                    reservation · Not proof of payment)
                  </p>
                  {canWriteOrders && (
                    <form className="sf-inline-form" onSubmit={handleAcceptQuote}>
                      <input
                        placeholder="Customer full name"
                        aria-label="Accepted by customer name"
                        value={acceptCustomerName}
                        onChange={(e) => setAcceptCustomerName(e.target.value)}
                        required
                      />
                      <select
                        aria-label="Acceptance method"
                        value={acceptMethod}
                        onChange={(e) =>
                          setAcceptMethod(
                            e.target.value as OrderQuoteAcceptanceDTO["acceptanceMethod"],
                          )
                        }
                      >
                        <option value="in_studio_signature">In-studio signature</option>
                        <option value="zalo_confirmed">Zalo confirmed</option>
                        <option value="sms_otp_record">SMS OTP record</option>
                        <option value="email_confirmation">Email confirmation</option>
                        <option value="staff_witnessed_verbal">Staff witnessed verbal</option>
                      </select>
                      <input
                        placeholder="Evidence ref (e.g. FORM-001)"
                        aria-label="Acceptance evidence reference"
                        value={acceptEvidence}
                        onChange={(e) => setAcceptEvidence(e.target.value)}
                        required
                      />
                      <button type="submit" data-testid="accept-quote-btn">
                        Accept Quote
                      </button>
                    </form>
                  )}
                </div>
              )}
            </div>
          )}

          {/* Partial-Return Checklist & Inspection Section */}
          {canManageCustody &&
            (selectedOrder.status === "checked_out" ||
              selectedOrder.status === "partially_returned") && (
              <div
                style={{
                  marginTop: "1rem",
                  borderTop: "1px solid var(--sf-border)",
                  paddingTop: "0.75rem",
                }}
                data-testid="partial-return-panel"
              >
                <h4>
                  Partial / Final Return Checklist (Outstanding: {checkedOutItems.length})
                </h4>
                <form onSubmit={handleRecordPartialReturn} className="sf-grid">
                  <div>
                    {checkedOutItems.map((item) => {
                      const assetObj = assets.find((a) => a.id === item.assetId);
                      const label = assetObj?.assetCode ?? item.assetId.slice(0, 8);
                      return (
                        <label
                          key={item.id}
                          style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}
                        >
                          <input
                            type="checkbox"
                            data-testid={`return-checkbox-${label}`}
                            checked={selectedReturnIds.includes(item.id)}
                            onChange={() => toggleReturnSelection(item.id)}
                          />
                          <span>
                            <code>{label}</code> (checked out)
                          </span>
                        </label>
                      );
                    })}
                  </div>
                  <div className="sf-inline-form">
                    <select
                      aria-label="Return inspection condition"
                      value={returnCondition}
                      onChange={(e) =>
                        setReturnCondition(
                          e.target.value as "excellent" | "good" | "fair" | "damaged" | "lost",
                        )
                      }
                    >
                      <option value="excellent">Excellent</option>
                      <option value="good">Good</option>
                      <option value="fair">Fair</option>
                      <option value="damaged">Damaged (opens incident)</option>
                      <option value="lost">Lost (opens critical incident)</option>
                    </select>
                    <input
                      aria-label="Return inspection notes"
                      placeholder="Inspection notes"
                      value={returnNotes}
                      onChange={(e) => setReturnNotes(e.target.value)}
                      required
                    />
                    <button
                      type="submit"
                      data-testid="record-return-btn"
                      disabled={selectedReturnIds.length === 0}
                    >
                      Record Return
                    </button>
                  </div>
                </form>
              </div>
            )}

          {lastReturnOutcome && lastReturnOutcome.affectedFutureReservationIds.length > 0 && (
            <div className="sf-alert" style={{ marginTop: "0.75rem" }}>
              Affected future reservations flagged (not deleted):{" "}
              {lastReturnOutcome.affectedFutureReservationIds.join(", ")}
            </div>
          )}
        </div>
      )}
    </section>
  );
}
