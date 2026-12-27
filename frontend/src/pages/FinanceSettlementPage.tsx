import { useCallback, useEffect, useState, type FormEvent } from "react";
import type {
  ManualReceiptDTO,
  OrderFinancialSummaryDTO,
  ProposedChargeDTO,
  RefundRequestDTO,
  RentalOrderDTO,
  StudioFlowClient,
} from "../api/client";

interface Props {
  client: StudioFlowClient;
  permissions: string[];
}

function formatVnd(amount: number): string {
  return `${amount.toLocaleString("en-US")} VND`;
}

function makeIdempotencyKey(prefix: string): string {
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

export function FinanceSettlementPage({ client, permissions }: Props) {
  const [orders, setOrders] = useState<RentalOrderDTO[]>([]);
  const [selectedOrderId, setSelectedOrderId] = useState<string>("");
  const [summary, setSummary] = useState<OrderFinancialSummaryDTO | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  // Manual receipt form state
  const [receiptCategory, setReceiptCategory] =
    useState<ManualReceiptDTO["category"]>("reservation_deposit");
  const [receiptAmount, setReceiptAmount] = useState("");
  const [receiptMethod, setReceiptMethod] =
    useState<ManualReceiptDTO["paymentMethod"]>("cash");
  const [receiptEvidence, setReceiptEvidence] = useState("");
  const [receiptNotes, setReceiptNotes] = useState("");
  const [receiptIdemKey, setReceiptIdemKey] = useState("");

  // Refund request form state
  const [refundCategory, setRefundCategory] =
    useState<RefundRequestDTO["depositCategory"]>("security_deposit");
  const [refundAmount, setRefundAmount] = useState("");
  const [refundReason, setRefundReason] = useState("");
  const [refundIdemKey, setRefundIdemKey] = useState("");

  // Refund decision / recording state
  const [decisionNotesById, setDecisionNotesById] = useState<Record<string, string>>({});
  const [refundMethodById, setRefundMethodById] = useState<
    Record<string, "cash" | "bank_transfer">
  >({});
  const [refundEvidenceById, setRefundEvidenceById] = useState<Record<string, string>>({});

  // Proposed charge form state
  const [chargeType, setChargeType] = useState<ProposedChargeDTO["chargeType"]>("damage_charge");
  const [chargeAmount, setChargeAmount] = useState("");
  const [chargeDescription, setChargeDescription] = useState("");
  const [chargeEvidence, setChargeEvidence] = useState("");

  // Reversal reason state
  const [reversalReasonById, setReversalReasonById] = useState<Record<string, string>>({});

  // Explicit liability allocation state
  const [allocCategory, setAllocCategory] = useState<"reservation_deposit" | "rental_prepayment">(
    "reservation_deposit",
  );
  const [allocAmount, setAllocAmount] = useState("");
  const [allocReason, setAllocReason] = useState("");

  const canRecordReceipt = permissions.includes("finance.receipt:record");
  const canRequestRefund = permissions.includes("finance.refund:request");
  const canApproveRefund = permissions.includes("finance.refund:approve");
  const canRecordRefund = permissions.includes("finance.refund:record");
  const canProposeCharge = permissions.includes("finance.charge:propose");
  const canDecideCharge = permissions.includes("finance.charge:decide");
  const canReverseEntry = permissions.includes("finance.reversal:post");
  const canFinalizeSettlement = permissions.includes("finance.settlement:finalize");

  const loadOrders = useCallback(async () => {
    try {
      const res = await client.listOrders(100, 0);
      setOrders(res.items);
      if (res.items.length > 0 && !selectedOrderId) {
        const preferred =
          res.items.find((o) => o.status !== "draft") ?? res.items[0];
        if (preferred) {
          setSelectedOrderId(preferred.id);
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load orders.");
    }
  }, [client, selectedOrderId]);

  const loadSummary = useCallback(
    async (orderId: string) => {
      if (!orderId) {
        setSummary(null);
        return;
      }
      setLoading(true);
      setError(null);
      try {
        const res = await client.getOrderFinancialSummary(orderId);
        setSummary(res);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load financial summary.");
      } finally {
        setLoading(false);
      }
    },
    [client],
  );

  useEffect(() => {
    void loadOrders();
  }, [loadOrders]);

  useEffect(() => {
    if (selectedOrderId) {
      void loadSummary(selectedOrderId);
    }
  }, [selectedOrderId, loadSummary]);

  async function handleRecordReceipt(e: FormEvent) {
    e.preventDefault();
    if (!selectedOrderId) return;
    setError(null);
    setNotice(null);
    const parsedAmount = Number(receiptAmount);
    if (!Number.isInteger(parsedAmount) || parsedAmount <= 0) {
      setError("Amount must be a positive integer in VND.");
      return;
    }
    const key = receiptIdemKey.trim() || makeIdempotencyKey("ui-rcpt");
    try {
      const created = await client.recordManualReceipt(
        selectedOrderId,
        {
          category: receiptCategory,
          amountVnd: parsedAmount,
          paymentMethod: receiptMethod,
          evidenceReference: receiptEvidence.trim() || null,
          notes: receiptNotes.trim() || null,
        },
        key,
      );
      setNotice(
        `Recorded ${formatVnd(created.amountVnd)} (${created.category}) as ` +
          `${created.verificationStatus} [key: ${created.idempotencyKey}].`,
      );
      setReceiptAmount("");
      setReceiptEvidence("");
      setReceiptNotes("");
      await loadSummary(selectedOrderId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to record manual receipt.");
    }
  }

  async function handleCreateRefundRequest(e: FormEvent) {
    e.preventDefault();
    if (!selectedOrderId) return;
    setError(null);
    setNotice(null);
    const parsedAmount = Number(refundAmount);
    if (!Number.isInteger(parsedAmount) || parsedAmount <= 0) {
      setError("Refund amount must be a positive integer in VND.");
      return;
    }
    const key = refundIdemKey.trim() || makeIdempotencyKey("ui-refreq");
    try {
      const created = await client.createRefundRequest(
        selectedOrderId,
        {
          depositCategory: refundCategory,
          amountVnd: parsedAmount,
          reason: refundReason.trim(),
        },
        key,
      );
      setNotice(
        `Refund request submitted for ${formatVnd(created.amountVnd)} ` +
          `(${created.depositCategory}) — awaiting authorized approval.`,
      );
      setRefundAmount("");
      setRefundReason("");
      setRefundIdemKey("");
      await loadSummary(selectedOrderId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to submit refund request.");
    }
  }

  async function handleRefundDecision(refundId: string, approve: boolean) {
    if (!selectedOrderId) return;
    setError(null);
    setNotice(null);
    const notes =
      decisionNotesById[refundId]?.trim() ||
      (approve ? "Approved after inspection review" : "Rejected after review");
    try {
      const updated = approve
        ? await client.approveRefundRequest(refundId, notes)
        : await client.rejectRefundRequest(refundId, notes);
      setNotice(`Refund request ${updated.id.slice(0, 8)} marked as ${updated.status}.`);
      await loadSummary(selectedOrderId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to decide refund request.");
    }
  }

  async function handleRecordRefund(refundId: string) {
    if (!selectedOrderId) return;
    setError(null);
    setNotice(null);
    const method = refundMethodById[refundId] ?? "bank_transfer";
    const evidence = refundEvidenceById[refundId]?.trim() || null;
    try {
      const updated = await client.recordRefundDisbursement(
        refundId,
        { paymentMethod: method, evidenceReference: evidence },
        makeIdempotencyKey(`ui-refrec-${refundId.slice(0, 6)}`),
      );
      setNotice(
        `Refund ${updated.id.slice(0, 8)} recorded as refunded (${formatVnd(updated.amountVnd)}, manually recorded/unverified).`,
      );
      await loadSummary(selectedOrderId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to record refund disbursement.");
    }
  }

  async function handleProposeCharge(e: FormEvent) {
    e.preventDefault();
    if (!selectedOrderId) return;
    setError(null);
    setNotice(null);
    const parsedAmount = Number(chargeAmount);
    if (!Number.isInteger(parsedAmount) || parsedAmount <= 0) {
      setError("Proposed charge must be a positive integer in VND.");
      return;
    }
    try {
      const created = await client.proposeCharge(selectedOrderId, {
        chargeType,
        amountVnd: parsedAmount,
        description: chargeDescription.trim(),
        evidenceReference: chargeEvidence.trim() || null,
      });
      setNotice(`Proposed ${created.chargeType} of ${formatVnd(created.amountVnd)} awaiting decision.`);
      setChargeAmount("");
      setChargeDescription("");
      setChargeEvidence("");
      await loadSummary(selectedOrderId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to propose charge.");
    }
  }

  async function handleDecideCharge(chargeId: string, approve: boolean) {
    if (!selectedOrderId) return;
    setError(null);
    setNotice(null);
    try {
      const updated = await client.decideProposedCharge(
        chargeId,
        {
          approve,
          decisionNotes: approve
            ? "Approved manual inspection charge"
            : "Rejected proposed charge",
        },
        makeIdempotencyKey(`ui-chg-${chargeId.slice(0, 6)}`),
      );
      setNotice(`Proposed charge ${updated.id.slice(0, 8)} marked as ${updated.status}.`);
      await loadSummary(selectedOrderId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to decide proposed charge.");
    }
  }

  async function handleReverseEntry(entryId: string) {
    if (!selectedOrderId) return;
    setError(null);
    setNotice(null);
    const reason =
      reversalReasonById[entryId]?.trim() || "Manual ledger correction reversal";
    try {
      await client.reverseJournalEntry(
        entryId,
        reason,
        makeIdempotencyKey(`ui-rev-${entryId.slice(0, 6)}`),
      );
      setNotice(`Posted balancing reversal entry for ${entryId.slice(0, 8)}.`);
      await loadSummary(selectedOrderId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to reverse journal entry.");
    }
  }

  async function handleAllocateLiability(e: FormEvent) {
    e.preventDefault();
    if (!selectedOrderId) return;
    setError(null);
    setNotice(null);
    const parsedAmount = Number(allocAmount);
    if (!Number.isInteger(parsedAmount) || parsedAmount <= 0) {
      setError("Allocation amount must be a positive integer in VND.");
      return;
    }
    try {
      const entry = await client.allocateLiabilityToOrder(
        selectedOrderId,
        {
          sourceCategory: allocCategory,
          amountVnd: parsedAmount,
          reason: allocReason.trim() || "Explicit allocation to order rental AR",
        },
        makeIdempotencyKey("ui-alloc"),
      );
      setNotice(
        `Posted ${entry.operationType} (${formatVnd(entry.totalDebitVnd)}) against rental AR.`,
      );
      setAllocAmount("");
      setAllocReason("");
      await loadSummary(selectedOrderId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to post liability allocation.");
    }
  }

  async function handleFinalizeSettlement() {
    if (!selectedOrderId) return;
    setError(null);
    setNotice(null);
    try {
      const updated = await client.finalizeOrderSettlement(selectedOrderId);
      setSummary(updated);
      setNotice(
        `Order ${updated.orderCode} financial settlement finalized (${updated.financialSettlementStatus}).`,
      );
      await loadOrders();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to finalize settlement.");
    }
  }

  return (
    <div className="sf-stack" data-testid="finance-settlement-page">
      <section className="sf-card">
        <h2>Financial Ledger &amp; Controlled Manual Settlement</h2>
        <p className="sf-muted" data-testid="finance-unverified-disclaimer">
          Controlled non-production manual recording mode. Every cash or bank-transfer entry is
          recorded as <strong>manually_recorded_unverified</strong> (external bank verification is
          not active). Security deposits remain strictly separated from rental revenue.
        </p>

        <div className="sf-row">
          <label style={{ flex: 1 }}>
            Select Rental Order
            <select
              aria-label="Select Rental Order"
              data-testid="finance-order-select"
              value={selectedOrderId}
              onChange={(e) => setSelectedOrderId(e.target.value)}
            >
              <option value="">-- Choose an order --</option>
              {orders.map((ord) => (
                <option key={ord.id} value={ord.id}>
                  {ord.orderCode} ({ord.status} / {ord.financialSettlementStatus})
                </option>
              ))}
            </select>
          </label>
          <button
            type="button"
            onClick={() => selectedOrderId && void loadSummary(selectedOrderId)}
          >
            Refresh Financial Summary
          </button>
        </div>

        {error && (
          <div className="sf-alert" role="alert" data-testid="finance-error">
            {error}
          </div>
        )}
        {notice && (
          <div className="sf-notice" data-testid="finance-notice">
            {notice}
          </div>
        )}
      </section>

      {loading && <div className="sf-card">Loading financial ledger...</div>}

      {summary && (
        <>
          <section className="sf-card" data-testid="finance-summary-panel">
            <h3>
              Order Financial Summary — <code>{summary.orderCode}</code>
            </h3>
            <div className="sf-row" style={{ gap: "1rem", flexWrap: "wrap" }}>
              <span className="sf-badge" data-testid="finance-operational-status">
                Operational: {summary.orderOperationalStatus}
              </span>
              <span className="sf-badge" data-testid="finance-settlement-status">
                Financial: {summary.financialSettlementStatus}
              </span>
              <span className="sf-badge">
                External Bank Verification:{" "}
                {summary.externalPaymentVerificationSupported ? "Active" : "Manual / Unverified"}
              </span>
            </div>

            <div className="sf-grid" style={{ marginTop: "1rem" }}>
              <div>
                <h4>Rental &amp; Approved Charge Obligations</h4>
                <ul>
                  <li>
                    Rental Charge Due:{" "}
                    <strong data-testid="sum-rental-due">
                      {formatVnd(summary.rentalChargeDueVnd)}
                    </strong>
                  </li>
                  <li>
                    Approved Damage Charges: <strong>{formatVnd(summary.approvedDamageChargesVnd)}</strong>
                  </li>
                  <li>
                    Approved Late Charges: <strong>{formatVnd(summary.approvedLateChargesVnd)}</strong>
                  </li>
                  <li>
                    Outstanding Rental Obligation:{" "}
                    <strong data-testid="sum-outstanding-rental">
                      {formatVnd(summary.outstandingRentalObligationVnd)}
                    </strong>
                  </li>
                </ul>
              </div>

              <div>
                <h4>Reservation Deposit Breakdown</h4>
                <ul>
                  <li>Quoted Due: {formatVnd(summary.reservationDepositDueVnd)}</li>
                  <li>
                    Recorded (Unverified):{" "}
                    <strong data-testid="sum-res-dep-received">
                      {formatVnd(summary.reservationDepositReceivedVnd)}
                    </strong>
                  </li>
                  <li>Recorded Refunded: {formatVnd(summary.reservationDepositRefundedVnd)}</li>
                  <li>
                    Allocated to AR:{" "}
                    <strong data-testid="sum-res-dep-allocated">
                      {formatVnd(summary.reservationDepositAllocatedVnd)}
                    </strong>
                  </li>
                  <li>Unapplied / Held: {formatVnd(summary.reservationDepositRefundableVnd)}</li>
                </ul>
              </div>

              <div>
                <h4>Rental Prepayment Breakdown</h4>
                <ul>
                  <li>Quoted Prepayment: {formatVnd(summary.rentalPrepaymentDueVnd)}</li>
                  <li>
                    Recorded (Unverified):{" "}
                    <strong data-testid="sum-prep-received">
                      {formatVnd(summary.rentalPrepaymentReceivedVnd)}
                    </strong>
                  </li>
                  <li>Recorded Refunded: {formatVnd(summary.rentalPrepaymentRefundedVnd)}</li>
                  <li>
                    Applied to AR:{" "}
                    <strong data-testid="sum-prep-applied">
                      {formatVnd(summary.rentalPrepaymentAppliedVnd)}
                    </strong>
                  </li>
                  <li>Unapplied / Held: {formatVnd(summary.rentalPrepaymentRefundableVnd)}</li>
                </ul>
              </div>

              <div>
                <h4>Refundable Security Deposit (Separate Liability)</h4>
                <ul>
                  <li>Quoted Security Deposit: {formatVnd(summary.securityDepositDueVnd)}</li>
                  <li>
                    Recorded (Unverified):{" "}
                    <strong data-testid="sum-sec-dep-received">
                      {formatVnd(summary.securityDepositReceivedVnd)}
                    </strong>
                  </li>
                  <li>
                    Recorded Refunded:{" "}
                    <strong data-testid="sum-sec-dep-refunded">
                      {formatVnd(summary.securityDepositRefundedVnd)}
                    </strong>
                  </li>
                  <li>
                    Remaining Refundable:{" "}
                    <strong data-testid="sum-sec-dep-refundable">
                      {formatVnd(summary.securityDepositRefundableVnd)}
                    </strong>
                  </li>
                </ul>
              </div>
            </div>

            <div style={{ marginTop: "1rem" }} data-testid="settlement-warnings-panel">
              <h4>Settlement Readiness</h4>
              {summary.settlementBlockers.length > 0 ? (
                <ul className="sf-alert" data-testid="settlement-blockers-list">
                  {summary.settlementBlockers.map((blocker) => (
                    <li key={blocker}>{blocker}</li>
                  ))}
                </ul>
              ) : (
                <p className="sf-muted" data-testid="settlement-ready-msg">
                  All financial and operational obligations are resolved.
                </p>
              )}

              {canFinalizeSettlement && summary.financialSettlementStatus === "pending_settlement" && (
                <button
                  type="button"
                  data-testid="finalize-settlement-btn"
                  disabled={!summary.canSettle}
                  onClick={() => void handleFinalizeSettlement()}
                >
                  Finalize Financial Settlement
                </button>
              )}
            </div>
          </section>

          {canRecordReceipt && summary.financialSettlementStatus === "pending_settlement" && (
            <section className="sf-card">
              <h3>Record Manual Receipt (Unverified)</h3>
              <form className="sf-grid" onSubmit={(e) => void handleRecordReceipt(e)}>
                <label>
                  Financial Category
                  <select
                    aria-label="Receipt financial category"
                    data-testid="receipt-category-select"
                    value={receiptCategory}
                    onChange={(e) =>
                      setReceiptCategory(e.target.value as ManualReceiptDTO["category"])
                    }
                  >
                    <option value="reservation_deposit">Reservation Deposit (Đặt cọc giữ lịch)</option>
                    <option value="rental_prepayment">Rental Prepayment (Tiền thuê trả trước)</option>
                    <option value="security_deposit">
                      Refundable Security Deposit (Ký cược / Thế chân)
                    </option>
                  </select>
                </label>
                <label>
                  Amount (VND)
                  <input
                    type="number"
                    min={1}
                    step={1}
                    required
                    aria-label="Receipt amount VND"
                    data-testid="receipt-amount-input"
                    value={receiptAmount}
                    onChange={(e) => setReceiptAmount(e.target.value)}
                  />
                </label>
                <label>
                  Payment Method
                  <select
                    aria-label="Receipt payment method"
                    data-testid="receipt-method-select"
                    value={receiptMethod}
                    onChange={(e) =>
                      setReceiptMethod(e.target.value as ManualReceiptDTO["paymentMethod"])
                    }
                  >
                    <option value="cash">Cash (Manual)</option>
                    <option value="bank_transfer">Bank Transfer (Manual / Unverified)</option>
                  </select>
                </label>
                <label>
                  Evidence Reference
                  <input
                    type="text"
                    aria-label="Receipt evidence reference"
                    data-testid="receipt-evidence-input"
                    placeholder="e.g. CASH-SLIP-01 or VCB-REF"
                    value={receiptEvidence}
                    onChange={(e) => setReceiptEvidence(e.target.value)}
                  />
                </label>
                <label>
                  Idempotency Key (optional)
                  <input
                    type="text"
                    aria-label="Receipt idempotency key"
                    data-testid="receipt-idem-input"
                    placeholder="Auto-generated if blank"
                    value={receiptIdemKey}
                    onChange={(e) => setReceiptIdemKey(e.target.value)}
                  />
                </label>
                <label>
                  Notes
                  <input
                    type="text"
                    aria-label="Receipt notes"
                    value={receiptNotes}
                    onChange={(e) => setReceiptNotes(e.target.value)}
                  />
                </label>
                <div style={{ alignSelf: "end" }}>
                  <button type="submit" data-testid="record-receipt-btn">
                    Record Manual Receipt
                  </button>
                </div>
              </form>
            </section>
          )}

          {canFinalizeSettlement && summary.financialSettlementStatus === "pending_settlement" && (
            <section className="sf-card" data-testid="liability-allocation-section">
              <h3>Explicit Deposit Allocation &amp; Prepayment Application</h3>
              <p className="sf-muted">
                Reservation deposits and rental prepayments never convert to revenue silently.
                Explicitly allocate held liabilities against rental AR (security deposits cannot be
                allocated).
              </p>
              <form className="sf-grid" onSubmit={(e) => void handleAllocateLiability(e)}>
                <label>
                  Source Liability
                  <select
                    aria-label="Allocation source liability"
                    data-testid="alloc-source-select"
                    value={allocCategory}
                    onChange={(e) =>
                      setAllocCategory(
                        e.target.value as "reservation_deposit" | "rental_prepayment",
                      )
                    }
                  >
                    <option value="reservation_deposit">Reservation Deposit</option>
                    <option value="rental_prepayment">Rental Prepayment</option>
                  </select>
                </label>
                <label>
                  Amount to Apply (VND)
                  <input
                    type="number"
                    min={1}
                    step={1}
                    required
                    aria-label="Allocation amount VND"
                    data-testid="alloc-amount-input"
                    value={allocAmount}
                    onChange={(e) => setAllocAmount(e.target.value)}
                  />
                </label>
                <label>
                  Accounting Reason
                  <input
                    type="text"
                    required
                    aria-label="Allocation reason"
                    data-testid="alloc-reason-input"
                    placeholder="e.g. Apply prepayment against recognized rental AR"
                    value={allocReason}
                    onChange={(e) => setAllocReason(e.target.value)}
                  />
                </label>
                <div style={{ alignSelf: "end" }}>
                  <button type="submit" data-testid="post-allocation-btn">
                    Apply Liability to AR
                  </button>
                </div>
              </form>
            </section>
          )}

          <section className="sf-card" data-testid="refund-requests-section">
            <h3>Refund Requests &amp; Disbursement Workflow</h3>
            {canRequestRefund && summary.financialSettlementStatus === "pending_settlement" && (
              <form
                className="sf-grid"
                style={{ marginBottom: "1rem" }}
                onSubmit={(e) => void handleCreateRefundRequest(e)}
              >
                <label>
                  Deposit Obligation
                  <select
                    aria-label="Refund deposit category"
                    data-testid="refund-category-select"
                    value={refundCategory}
                    onChange={(e) =>
                      setRefundCategory(e.target.value as RefundRequestDTO["depositCategory"])
                    }
                  >
                    <option value="security_deposit">Refundable Security Deposit</option>
                    <option value="reservation_deposit">Reservation Deposit</option>
                    <option value="rental_prepayment">Rental Prepayment</option>
                  </select>
                </label>
                <label>
                  Refund Amount (VND)
                  <input
                    type="number"
                    min={1}
                    step={1}
                    required
                    aria-label="Refund amount VND"
                    data-testid="refund-amount-input"
                    value={refundAmount}
                    onChange={(e) => setRefundAmount(e.target.value)}
                  />
                </label>
                <label>
                  Reason
                  <input
                    type="text"
                    required
                    aria-label="Refund reason"
                    data-testid="refund-reason-input"
                    placeholder="e.g. Gown returned clean, refund full security deposit"
                    value={refundReason}
                    onChange={(e) => setRefundReason(e.target.value)}
                  />
                </label>
                <label>
                  Idempotency Key (optional)
                  <input
                    type="text"
                    aria-label="Refund idempotency key"
                    data-testid="refund-idem-input"
                    value={refundIdemKey}
                    onChange={(e) => setRefundIdemKey(e.target.value)}
                  />
                </label>
                <div style={{ alignSelf: "end" }}>
                  <button type="submit" data-testid="submit-refund-request-btn">
                    Submit Refund Request
                  </button>
                </div>
              </form>
            )}

            {summary.refundRequests.length === 0 ? (
              <p className="sf-muted">No refund requests recorded for this order.</p>
            ) : (
              <table className="sf-table">
                <thead>
                  <tr>
                    <th>Category</th>
                    <th>Amount</th>
                    <th>Status</th>
                    <th>Reason</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {summary.refundRequests.map((rr) => (
                    <tr key={rr.id} data-testid={`refund-row-${rr.status}`}>
                      <td>{rr.depositCategory}</td>
                      <td>{formatVnd(rr.amountVnd)}</td>
                      <td>
                        <span className="sf-badge" data-testid="refund-status-badge">
                          {rr.status}
                        </span>
                      </td>
                      <td>{rr.reason}</td>
                      <td>
                        {rr.status === "requested" && canApproveRefund && (
                          <div className="sf-row" style={{ gap: "0.5rem" }}>
                            <input
                              type="text"
                              placeholder="Approval / rejection notes"
                              aria-label={`Decision notes ${rr.id}`}
                              value={decisionNotesById[rr.id] ?? ""}
                              onChange={(e) =>
                                setDecisionNotesById((prev) => ({
                                  ...prev,
                                  [rr.id]: e.target.value,
                                }))
                              }
                            />
                            <button
                              type="button"
                              data-testid="approve-refund-btn"
                              onClick={() => void handleRefundDecision(rr.id, true)}
                            >
                              Approve Refund
                            </button>
                            <button
                              type="button"
                              data-testid="reject-refund-btn"
                              onClick={() => void handleRefundDecision(rr.id, false)}
                            >
                              Reject
                            </button>
                          </div>
                        )}
                        {rr.status === "approved" && canRecordRefund && (
                          <div className="sf-row" style={{ gap: "0.5rem" }}>
                            <select
                              aria-label={`Refund payout method ${rr.id}`}
                              value={refundMethodById[rr.id] ?? "bank_transfer"}
                              onChange={(e) =>
                                setRefundMethodById((prev) => ({
                                  ...prev,
                                  [rr.id]: e.target.value as "cash" | "bank_transfer",
                                }))
                              }
                            >
                              <option value="bank_transfer">Bank Transfer (Manual)</option>
                              <option value="cash">Cash (Manual)</option>
                            </select>
                            <input
                              type="text"
                              placeholder="Disbursement reference"
                              aria-label={`Refund payout evidence ${rr.id}`}
                              value={refundEvidenceById[rr.id] ?? ""}
                              onChange={(e) =>
                                setRefundEvidenceById((prev) => ({
                                  ...prev,
                                  [rr.id]: e.target.value,
                                }))
                              }
                            />
                            <button
                              type="button"
                              data-testid="record-refund-btn"
                              onClick={() => void handleRecordRefund(rr.id)}
                            >
                              Record as Refunded
                            </button>
                          </div>
                        )}
                        {rr.status === "recorded_as_refunded" && (
                          <span className="sf-muted">
                            Disbursed ({rr.paymentMethod ?? "manual"} / unverified)
                          </span>
                        )}
                        {rr.status === "rejected" && (
                          <span className="sf-muted">Rejected: {rr.decisionNotes}</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </section>

          <section className="sf-card">
            <h3>Proposed Damage &amp; Late Charges</h3>
            {canProposeCharge && summary.financialSettlementStatus === "pending_settlement" && (
              <form
                className="sf-grid"
                style={{ marginBottom: "1rem" }}
                onSubmit={(e) => void handleProposeCharge(e)}
              >
                <label>
                  Charge Type
                  <select
                    aria-label="Proposed charge type"
                    value={chargeType}
                    onChange={(e) =>
                      setChargeType(e.target.value as ProposedChargeDTO["chargeType"])
                    }
                  >
                    <option value="damage_charge">Damage Charge</option>
                    <option value="late_charge">Late Return Charge</option>
                  </select>
                </label>
                <label>
                  Proposed Amount (VND)
                  <input
                    type="number"
                    min={1}
                    step={1}
                    required
                    aria-label="Proposed charge amount VND"
                    value={chargeAmount}
                    onChange={(e) => setChargeAmount(e.target.value)}
                  />
                </label>
                <label>
                  Description
                  <input
                    type="text"
                    required
                    aria-label="Proposed charge description"
                    value={chargeDescription}
                    onChange={(e) => setChargeDescription(e.target.value)}
                  />
                </label>
                <label>
                  Evidence Reference
                  <input
                    type="text"
                    aria-label="Proposed charge evidence"
                    value={chargeEvidence}
                    onChange={(e) => setChargeEvidence(e.target.value)}
                  />
                </label>
                <div style={{ alignSelf: "end" }}>
                  <button type="submit">Propose Charge</button>
                </div>
              </form>
            )}
            {summary.proposedCharges.length === 0 ? (
              <p className="sf-muted">No proposed damage or late charges.</p>
            ) : (
              <table className="sf-table">
                <thead>
                  <tr>
                    <th>Type</th>
                    <th>Amount</th>
                    <th>Status</th>
                    <th>Description</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {summary.proposedCharges.map((ch) => (
                    <tr key={ch.id}>
                      <td>{ch.chargeType}</td>
                      <td>{formatVnd(ch.amountVnd)}</td>
                      <td>
                        <span className="sf-badge">{ch.status}</span>
                      </td>
                      <td>{ch.description}</td>
                      <td>
                        {ch.status === "proposed" && canDecideCharge && (
                          <div className="sf-row" style={{ gap: "0.5rem" }}>
                            <button
                              type="button"
                              onClick={() => void handleDecideCharge(ch.id, true)}
                            >
                              Approve Charge
                            </button>
                            <button
                              type="button"
                              onClick={() => void handleDecideCharge(ch.id, false)}
                            >
                              Reject Charge
                            </button>
                          </div>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </section>

          <section className="sf-card" data-testid="finance-movements-section">
            <h3>Append-Only Financial Ledger Movements</h3>
            {summary.movements.length === 0 ? (
              <p className="sf-muted">No posted journal entries for this order yet.</p>
            ) : (
              <table className="sf-table">
                <thead>
                  <tr>
                    <th>Entry #</th>
                    <th>Operation</th>
                    <th>Verification</th>
                    <th>Debit / Credit</th>
                    <th>Description</th>
                    <th>Correction</th>
                  </tr>
                </thead>
                <tbody>
                  {summary.movements.map((mv) => (
                    <tr key={mv.id} data-testid="finance-movement-row">
                      <td>
                        <code>{mv.entryNumber}</code>
                      </td>
                      <td>{mv.operationType}</td>
                      <td>
                        <span className="sf-badge">{mv.verificationStatus}</span>
                      </td>
                      <td>
                        DR {formatVnd(mv.totalDebitVnd)} / CR {formatVnd(mv.totalCreditVnd)}
                      </td>
                      <td>{mv.description}</td>
                      <td>
                        {mv.reversedByEntryId ? (
                          <span className="sf-muted">Reversed</span>
                        ) : mv.operationType === "post_reversal" ? (
                          <span className="sf-muted">Reversal Entry</span>
                        ) : canReverseEntry ? (
                          <div className="sf-row" style={{ gap: "0.5rem" }}>
                            <input
                              type="text"
                              placeholder="Reversal reason"
                              aria-label={`Reversal reason ${mv.id}`}
                              value={reversalReasonById[mv.id] ?? ""}
                              onChange={(e) =>
                                setReversalReasonById((prev) => ({
                                  ...prev,
                                  [mv.id]: e.target.value,
                                }))
                              }
                            />
                            <button
                              type="button"
                              data-testid="reverse-entry-btn"
                              onClick={() => void handleReverseEntry(mv.id)}
                            >
                              Reverse Entry
                            </button>
                          </div>
                        ) : (
                          <span className="sf-muted">Owner only</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </section>
        </>
      )}
    </div>
  );
}
