import { useCallback, useEffect, useState, type FormEvent } from "react";
import type {
  CurrentRentalPolicyDTO,
  QuotePreviewDTO,
  RentalPolicyVersionDTO,
  StudioFlowClient,
} from "../api/client";
import { formatTenantVnIso } from "../utils/dates";

interface RentalPolicyPageProps {
  client: StudioFlowClient;
  permissions: string[];
}

function formatVnd(amount: number): string {
  return `${amount.toLocaleString("en-US")} VND`;
}

export function RentalPolicyPage({ client, permissions }: RentalPolicyPageProps) {
  const canManagePolicy = permissions.includes("rental.policy:manage");

  const [currentPolicy, setCurrentPolicy] = useState<CurrentRentalPolicyDTO | null>(null);
  const [versions, setVersions] = useState<RentalPolicyVersionDTO[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Draft editor state (supports creating new draft OR editing existing draft version)
  const [editingDraftId, setEditingDraftId] = useState<string | null>(null);
  const [title, setTitle] = useState("Standard Bridal Rental Policy");
  const [pricingMode, setPricingMode] = useState<RentalPolicyVersionDTO["pricingMode"]>("per_day");
  const [roundingRule, setRoundingRule] =
    useState<RentalPolicyVersionDTO["durationRoundingRule"]>("ceiling_24h_block");
  const [sessionHours, setSessionHours] = useState("4");

  const [resDepMode, setResDepMode] =
    useState<RentalPolicyVersionDTO["reservationDepositMode"]>("percentage");
  const [resDepFixed, setResDepFixed] = useState("300000");
  const [resDepPercent, setResDepPercent] = useState("30.00");

  const [secDepMode, setSecDepMode] =
    useState<RentalPolicyVersionDTO["securityDepositMode"]>("fixed");
  const [secDepFixed, setSecDepFixed] = useState("500000");
  const [secDepPercent, setSecDepPercent] = useState("20.00");

  const [prepayMode, setPrepayMode] =
    useState<RentalPolicyVersionDTO["rentalPrepaymentMode"]>("full_at_handover");
  const [prepayPercent, setPrepayPercent] = useState("50.00");
  const [graceMinutes, setGraceMinutes] = useState("30");

  // Quote preview state (dynamic dates in Asia/Ho_Chi_Minh)
  const [previewPolicyId, setPreviewPolicyId] = useState("");
  const [previewStartsAt, setPreviewStartsAt] = useState(() => formatTenantVnIso(1, 9, 0));
  const [previewEndsAt, setPreviewEndsAt] = useState(() => formatTenantVnIso(3, 10, 0));
  const [previewRateVnd, setPreviewRateVnd] = useState("1000000");
  const [previewAssetValueVnd, setPreviewAssetValueVnd] = useState("5000000");
  const [quote, setQuote] = useState<QuotePreviewDTO | null>(null);

  const loadPolicies = useCallback(async () => {
    setError(null);
    try {
      const [cur, vers] = await Promise.all([
        client.getCurrentRentalPolicy(),
        client.listRentalPolicyVersions(),
      ]);
      setCurrentPolicy(cur);
      setVersions(vers);
      if (!previewPolicyId && cur.policy) {
        setPreviewPolicyId(cur.policy.id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load rental policies.");
    }
  }, [client, previewPolicyId]);

  useEffect(() => {
    void loadPolicies();
  }, [loadPolicies]);

  function handlePricingModeChange(next: RentalPolicyVersionDTO["pricingMode"]) {
    setPricingMode(next);
    if (next === "per_day") setRoundingRule("ceiling_24h_block");
    if (next === "per_session") setRoundingRule("session_block");
    if (next === "per_hour") setRoundingRule("ceiling_hour");
  }

  function loadDraftIntoEditor(v: RentalPolicyVersionDTO) {
    if (v.status !== "draft") return;
    setEditingDraftId(v.id);
    setTitle(v.title);
    setPricingMode(v.pricingMode);
    setRoundingRule(v.durationRoundingRule);
    setSessionHours(String(v.sessionDurationHours));
    setResDepMode(v.reservationDepositMode);
    if (v.reservationDepositFixedVnd != null) setResDepFixed(String(v.reservationDepositFixedVnd));
    if (v.reservationDepositPercent != null) setResDepPercent(String(v.reservationDepositPercent));
    setSecDepMode(v.securityDepositMode);
    if (v.securityDepositFixedVnd != null) setSecDepFixed(String(v.securityDepositFixedVnd));
    if (v.securityDepositPercent != null) setSecDepPercent(String(v.securityDepositPercent));
    setPrepayMode(v.rentalPrepaymentMode);
    if (v.rentalPrepaymentPercent != null) setPrepayPercent(String(v.rentalPrepaymentPercent));
    setGraceMinutes(String(v.lateReturnGraceMinutes));
    setNotice(`Editing draft policy v${v.versionNumber} — submit form above to save changes.`);
  }

  async function handleSaveDraft(e: FormEvent) {
    e.preventDefault();
    if (!canManagePolicy) return;
    setError(null);
    setNotice(null);
    const body = {
      title: title.trim(),
      pricingMode,
      durationRoundingRule: roundingRule,
      sessionDurationHours: Number(sessionHours),
      reservationDepositMode: resDepMode,
      reservationDepositFixedVnd: resDepMode === "fixed" ? Number(resDepFixed) : null,
      reservationDepositPercent: resDepMode === "percentage" ? resDepPercent : null,
      securityDepositMode: secDepMode,
      securityDepositFixedVnd: secDepMode === "fixed" ? Number(secDepFixed) : null,
      securityDepositPercent: secDepMode === "percentage_asset_value" ? secDepPercent : null,
      rentalPrepaymentMode: prepayMode,
      rentalPrepaymentPercent: prepayMode === "percentage" ? prepayPercent : null,
      cancellationHandlingMode: "manual_review" as const,
      lateReturnHandlingMode: "manual_decision" as const,
      lateReturnGraceMinutes: Number(graceMinutes),
      damageHandlingMode: "manual_inspection_charge" as const,
    };
    try {
      if (editingDraftId) {
        const updated = await client.updateRentalPolicyDraft(editingDraftId, body);
        setEditingDraftId(null);
        setPreviewPolicyId(updated.id);
        setNotice(`Updated draft policy v${updated.versionNumber} (${updated.title}).`);
      } else {
        const created = await client.createRentalPolicyDraft(body);
        setPreviewPolicyId(created.id);
        setNotice(`Saved draft policy v${created.versionNumber} (${created.title}).`);
      }
      await loadPolicies();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save draft policy.");
    }
  }

  async function handlePublish(versionId: string) {
    if (!canManagePolicy) return;
    setError(null);
    setNotice(null);
    try {
      const pub = await client.publishRentalPolicyDraft(versionId);
      setPreviewPolicyId(pub.id);
      setNotice(
        `Published policy v${pub.versionNumber}. Order confirmation remains gated until financial settlement is enabled.`,
      );
      await loadPolicies();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to publish policy version.");
    }
  }

  async function handlePreviewQuote(e: FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      const result = await client.previewRentalQuote({
        policyVersionId: previewPolicyId || undefined,
        startsAt: previewStartsAt,
        endsAt: previewEndsAt,
        items: [
          {
            label: "Bridal Gown Preview",
            unitRateVnd: Number(previewRateVnd),
            assetDeclaredValueVnd: Number(previewAssetValueVnd),
            quantity: 1,
          },
        ],
      });
      setQuote(result);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to compute quote preview.");
    }
  }

  if (!canManagePolicy) {
    return (
      <section className="sf-card" data-testid="policy-forbidden">
        <h2>Rental Policy Settings</h2>
        <div className="sf-alert">Only Studio Owners can configure and publish rental policies.</div>
      </section>
    );
  }

  return (
    <section className="sf-grid" data-testid="rental-policy-page">
      {error && (
        <div className="sf-alert" role="alert">
          {error}
        </div>
      )}
      {notice && (
        <div className="sf-notice" role="status" data-testid="policy-notice">
          {notice}
        </div>
      )}

      <div className="sf-card">
        <h2>Studio Rental Policy Settings (Owner Only)</h2>
        <p className="sf-muted">
          <strong>Important:</strong> Configuring or publishing a studio policy defines your
          non-financial quote terms only. It is NOT an accepted customer contract, does NOT process
          payments, and does NOT unlock order confirmation.
        </p>
        <p>
          Current Effective Policy:{" "}
          {currentPolicy?.policy ? (
            <span className="sf-badge" data-testid="current-published-policy">
              v{currentPolicy.policy.versionNumber} — {currentPolicy.policy.title}
            </span>
          ) : (
            <span className="sf-badge sf-badge-alt">None published yet</span>
          )}
        </p>

        <form className="sf-branding-form" onSubmit={handleSaveDraft} data-testid="policy-draft-form">
          <label>
            Policy Version Title
            <input
              type="text"
              aria-label="Policy Version Title"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              required
            />
          </label>

          <div className="sf-color-row">
            <label>
              Pricing Mode
              <select
                aria-label="Pricing Mode"
                value={pricingMode}
                onChange={(e) =>
                  handlePricingModeChange(e.target.value as RentalPolicyVersionDTO["pricingMode"])
                }
              >
                <option value="per_day">Per Day</option>
                <option value="per_session">Per Session</option>
                <option value="per_hour">Per Hour</option>
              </select>
            </label>

            <label>
              Duration Rounding Rule
              <select
                aria-label="Duration Rounding Rule"
                value={roundingRule}
                onChange={(e) =>
                  setRoundingRule(
                    e.target.value as RentalPolicyVersionDTO["durationRoundingRule"],
                  )
                }
              >
                {pricingMode === "per_day" && (
                  <>
                    <option value="ceiling_24h_block">Ceiling 24h Block</option>
                    <option value="calendar_date_span">Calendar Date Span</option>
                  </>
                )}
                {pricingMode === "per_session" && (
                  <option value="session_block">Session Block</option>
                )}
                {pricingMode === "per_hour" && <option value="ceiling_hour">Ceiling Hour</option>}
              </select>
            </label>

            {pricingMode === "per_session" && (
              <label>
                Session Hours
                <input
                  type="number"
                  min={1}
                  max={24}
                  value={sessionHours}
                  onChange={(e) => setSessionHours(e.target.value)}
                />
              </label>
            )}
          </div>

          <div className="sf-color-row">
            <label>
              Reservation Deposit (Đặt cọc giữ lịch)
              <select
                aria-label="Reservation Deposit Mode"
                value={resDepMode}
                onChange={(e) =>
                  setResDepMode(
                    e.target.value as RentalPolicyVersionDTO["reservationDepositMode"],
                  )
                }
              >
                <option value="none">None</option>
                <option value="fixed">Fixed VND</option>
                <option value="percentage">Percentage of Rental Price</option>
              </select>
            </label>
            {resDepMode === "fixed" && (
              <label>
                Reservation Deposit Fixed (VND)
                <input
                  type="number"
                  min={0}
                  aria-label="Reservation Deposit Fixed VND"
                  value={resDepFixed}
                  onChange={(e) => setResDepFixed(e.target.value)}
                />
              </label>
            )}
            {resDepMode === "percentage" && (
              <label>
                Reservation Deposit (%)
                <input
                  type="text"
                  aria-label="Reservation Deposit Percent"
                  value={resDepPercent}
                  onChange={(e) => setResDepPercent(e.target.value)}
                />
              </label>
            )}
          </div>

          <div className="sf-color-row">
            <label>
              Refundable Security Deposit (Ký cược / Thế chân)
              <select
                aria-label="Security Deposit Mode"
                value={secDepMode}
                onChange={(e) =>
                  setSecDepMode(e.target.value as RentalPolicyVersionDTO["securityDepositMode"])
                }
              >
                <option value="none">None</option>
                <option value="fixed">Fixed VND</option>
                <option value="percentage_asset_value">Percentage of Asset Value</option>
              </select>
            </label>
            {secDepMode === "fixed" && (
              <label>
                Security Deposit Fixed (VND)
                <input
                  type="number"
                  min={0}
                  aria-label="Security Deposit Fixed VND"
                  value={secDepFixed}
                  onChange={(e) => setSecDepFixed(e.target.value)}
                />
              </label>
            )}
            {secDepMode === "percentage_asset_value" && (
              <label>
                Security Deposit (% Asset Value)
                <input
                  type="text"
                  aria-label="Security Deposit Percent"
                  value={secDepPercent}
                  onChange={(e) => setSecDepPercent(e.target.value)}
                />
              </label>
            )}
          </div>

          <div className="sf-color-row">
            <label>
              Rental Prepayment (Tiền thuê trả trước)
              <select
                aria-label="Rental Prepayment Mode"
                value={prepayMode}
                onChange={(e) =>
                  setPrepayMode(e.target.value as RentalPolicyVersionDTO["rentalPrepaymentMode"])
                }
              >
                <option value="none">None</option>
                <option value="full_at_handover">Remaining Rental Full at Handover</option>
                <option value="percentage">Percentage of Rental Price</option>
              </select>
            </label>
            {prepayMode === "percentage" && (
              <label>
                Prepayment (%)
                <input
                  type="text"
                  value={prepayPercent}
                  onChange={(e) => setPrepayPercent(e.target.value)}
                />
              </label>
            )}
            <label>
              Late Return Grace (Minutes)
              <input
                type="number"
                min={0}
                max={1440}
                value={graceMinutes}
                onChange={(e) => setGraceMinutes(e.target.value)}
              />
            </label>
          </div>

          <div className="sf-muted">
            MVP Safeguards: Cancellation = <code>manual_review</code> · Late Return ={" "}
            <code>manual_decision</code> · Damage = <code>manual_inspection_charge</code> (no
            automatic forfeiture, penalties, or deductions).
          </div>

          <div>
            <button type="submit">Save Draft Policy</button>
          </div>
        </form>
      </div>

      <div className="sf-card">
        <h3>Policy Versions ({versions.length})</h3>
        <div className="sf-table-wrap">
          <table className="sf-table" data-testid="policy-versions-table">
            <thead>
              <tr>
                <th>Version</th>
                <th>Title</th>
                <th>Status</th>
                <th>Pricing / Rounding</th>
                <th>Reservation / Security Deposit</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {versions.map((v) => (
                <tr key={v.id} data-testid={`policy-version-v${v.versionNumber}`}>
                  <td><code>v{v.versionNumber}</code></td>
                  <td>{v.title}</td>
                  <td>
                    <span
                      className={
                        v.status === "published"
                          ? "sf-badge"
                          : v.status === "draft"
                            ? "sf-badge sf-badge-alt"
                            : "sf-badge sf-badge-danger"
                      }
                    >
                      {v.status}
                    </span>
                  </td>
                  <td>
                    {v.pricingMode} ({v.durationRoundingRule})
                  </td>
                  <td>
                    res: {v.reservationDepositMode} · sec: {v.securityDepositMode}
                  </td>
                  <td>
                    {v.status === "draft" && (
                      <div className="sf-row" style={{ gap: "0.35rem" }}>
                        <button
                          type="button"
                          data-testid={`edit-policy-v${v.versionNumber}`}
                          onClick={() => loadDraftIntoEditor(v)}
                        >
                          Edit Draft
                        </button>
                        <button
                          type="button"
                          data-testid={`publish-policy-v${v.versionNumber}`}
                          onClick={() => void handlePublish(v.id)}
                        >
                          Publish Version
                        </button>
                      </div>
                    )}
                    {v.status !== "draft" && <span className="sf-muted">Immutable</span>}
                  </td>
                </tr>
              ))}
              {versions.length === 0 && (
                <tr>
                  <td colSpan={6} className="sf-muted">
                    No policy versions created yet.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      <div className="sf-card">
        <h3>Non-Financial Quote Preview</h3>
        <form className="sf-inline-form" onSubmit={handlePreviewQuote}>
          <select
            aria-label="Preview Policy Version"
            value={previewPolicyId}
            onChange={(e) => setPreviewPolicyId(e.target.value)}
          >
            <option value="">Use current published policy</option>
            {versions.map((v) => (
              <option key={v.id} value={v.id}>
                v{v.versionNumber} ({v.status}) — {v.title}
              </option>
            ))}
          </select>
          <input
            aria-label="Preview Start"
            value={previewStartsAt}
            onChange={(e) => setPreviewStartsAt(e.target.value)}
            required
          />
          <input
            aria-label="Preview End"
            value={previewEndsAt}
            onChange={(e) => setPreviewEndsAt(e.target.value)}
            required
          />
          <input
            type="number"
            min={0}
            aria-label="Unit Rate VND"
            placeholder="Unit rate VND"
            value={previewRateVnd}
            onChange={(e) => setPreviewRateVnd(e.target.value)}
            required
          />
          <input
            type="number"
            min={0}
            aria-label="Asset Value VND"
            placeholder="Asset value VND"
            value={previewAssetValueVnd}
            onChange={(e) => setPreviewAssetValueVnd(e.target.value)}
            required
          />
          <button type="submit">Preview Quote</button>
        </form>

        {quote && (
          <div className="sf-card" data-testid="quote-preview-result">
            <p className="sf-muted">
              Non-financial preview using policy <code>v{quote.policyVersionNumber}</code> (
              <code>{quote.policyVersionId.slice(0, 8)}</code>) · Billable units:{" "}
              <strong>{quote.billableUnits}</strong> ({quote.durationRoundingRule}) · Contract
              accepted: <strong>NO</strong> · Financial movement created: <strong>NO</strong>
            </p>
            <ul className="sf-list">
              <li>
                Rental Charge Estimate:{" "}
                <strong data-testid="quote-rental-charge">
                  {formatVnd(quote.breakdown.rentalChargeVnd)}
                </strong>
              </li>
              <li>
                Reservation Deposit (Đặt cọc giữ lịch):{" "}
                <strong data-testid="quote-res-deposit">
                  {formatVnd(quote.breakdown.reservationDepositVnd)}
                </strong>
              </li>
              <li>
                Rental Prepayment (Tiền thuê trả trước):{" "}
                <strong data-testid="quote-prepayment">
                  {formatVnd(quote.breakdown.rentalPrepaymentVnd)}
                </strong>
              </li>
              <li>
                Refundable Security Deposit (Ký cược / Thế chân — separate from revenue):{" "}
                <strong data-testid="quote-sec-deposit">
                  {formatVnd(quote.breakdown.refundableSecurityDepositVnd)}
                </strong>
              </li>
              <li>
                Total Due Before Handover (incl. refundable security deposit):{" "}
                <strong>{formatVnd(quote.breakdown.totalDueBeforeHandoverVnd)}</strong>
              </li>
            </ul>
          </div>
        )}
      </div>
    </section>
  );
}
