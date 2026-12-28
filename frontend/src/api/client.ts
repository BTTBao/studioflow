export interface ApiErrorBody {
  error?: {
    code?: string;
    message?: string;
  };
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export interface TenantContextInfo {
  tenantId: string;
  userId: string;
  membershipId: string;
  role: string;
  permissions: string[];
}

export interface CustomerItem {
  id: string;
  tenantId: string;
  fullName: string;
  phone: string;
  email: string | null;
  notes: string | null;
  isActive: boolean;
}

export interface ProductItem {
  id: string;
  tenantId: string;
  categoryId: string | null;
  sku: string;
  name: string;
  description: string | null;
  isActive: boolean;
}

export interface VariantItem {
  id: string;
  tenantId: string;
  productId: string;
  variantCode: string;
  sizeLabel: string;
  color: string;
  isActive: boolean;
}

export interface PhysicalAssetItem {
  id: string;
  tenantId: string;
  variantId: string | null;
  assetCode: string;
  sizeLabel: string | null;
  conditionGrade: "new" | "excellent" | "good" | "fair" | "damaged";
  lifecycleStatus:
    | "available"
    | "reserved"
    | "checked_out"
    | "cleaning"
    | "maintenance"
    | "damaged"
    | "lost"
    | "retired";
  custodyStatus: "in_studio" | "with_customer" | "in_laundry" | "in_repair" | "lost";
  notes: string | null;
}

export interface RentalOrderItemDTO {
  id: string;
  tenantId: string;
  orderId: string;
  assetId: string;
  startsAt: string;
  endsAt: string;
  status: "draft" | "reserved" | "checked_out" | "returned" | "cancelled";
  unitPriceSnapshotAmount: string | null;
  priceSnapshotCurrency: string;
}

export interface RentalOrderDTO {
  id: string;
  tenantId: string;
  customerId: string;
  orderCode: string;
  status: "draft" | "confirmed" | "checked_out" | "partially_returned" | "returned" | "cancelled";
  startsAt: string;
  endsAt: string;
  notes: string | null;
  policyVersionId?: string | null;
  confirmedQuoteId?: string | null;
  financialSettlementStatus?: "pending_settlement" | "settled";
  version: number;
  items: RentalOrderItemDTO[];
}

export interface ConfirmationEligibilityDTO {
  orderId: string;
  productionPolicyApproved: boolean;
  sandboxConfirmationEnabled: boolean;
  hasValidAcceptedQuote: boolean;
  acceptedQuoteId: string | null;
  eligibleForSandboxConfirmation: boolean;
  blockers: string[];
}

export interface OrderReturnOutcomeDTO {
  order: RentalOrderDTO;
  outstandingItemCount: number;
  returnedItems: Array<{
    orderItemId: string;
    assetId: string;
    assetCode: string;
    inspectionCondition: string;
    affectedFutureReservationIds: string[];
    incidents: IncidentDTO[];
  }>;
  affectedFutureReservationIds: string[];
}

export interface OperationalBlockDTO {
  id: string;
  assetId: string;
  blockType: "cleaning" | "maintenance";
  status: "active" | "completed" | "cancelled";
  startsAt: string;
  endsAt: string;
  notes: string | null;
}

export interface IncidentDTO {
  id: string;
  assetId: string;
  incidentType: "late_return" | "damage" | "lost_asset" | "maintenance_conflict";
  status: "open" | "resolved";
  severity: "low" | "medium" | "high" | "critical";
  description: string;
  reportedAt: string;
  resolutionReason: string | null;
  resolvedAt: string | null;
  affectedReservationIds: string[];
}

export type AvailabilityState = "booked" | "custody_unavailable" | "cleaning" | "maintenance";

export interface CalendarReservationItemDTO {
  id: string;
  orderItemId: string | null;
  startsAt: string;
  endsAt: string;
  status: "active" | "released";
  state: AvailabilityState;
}

export interface CalendarBlockItemDTO {
  id: string;
  sourceReservationId: string | null;
  blockType: "cleaning" | "maintenance";
  state: AvailabilityState;
  status: "active" | "completed" | "cancelled";
  startsAt: string;
  endsAt: string;
  notes: string | null;
}

export interface CalendarIncidentSummaryDTO {
  id: string;
  incidentType: "late_return" | "damage" | "lost_asset" | "maintenance_conflict";
  severity: "low" | "medium" | "high" | "critical";
  status: "open" | "resolved";
  description: string;
  reportedAt: string;
  affectedReservationIds: string[];
}

export interface CustodyUnavailabilityDTO {
  state: AvailabilityState;
  custodyStatus: PhysicalAssetItem["custodyStatus"];
  lifecycleStatus: PhysicalAssetItem["lifecycleStatus"];
  conditionGrade: PhysicalAssetItem["conditionGrade"];
  isOverdue: boolean;
  knownEndAt: string | null;
  reasons: string[];
  openIncidentIds: string[];
}

export interface CalendarTimelineEntryDTO {
  state: AvailabilityState;
  sourceType: "reservation" | "custody" | "operational_block" | "incident";
  sourceId: string;
  startsAt: string;
  endsAt: string | null;
  isOpenEnded: boolean;
  label: string;
}

export interface CalendarConflictDTO {
  conflictType:
    | "maintenance_overlap"
    | "cleaning_overlap"
    | "open_incident_impact"
    | "custody_unavailable_overlap";
  affectedReservationId: string;
  sourceType: "reservation" | "custody" | "operational_block" | "incident";
  sourceId: string;
  severity: "low" | "medium" | "high" | "critical";
  summary: string;
}

export interface AssetCalendarRowDTO {
  assetId: string;
  assetCode: string;
  variantId: string | null;
  sizeLabel: string | null;
  conditionGrade: PhysicalAssetItem["conditionGrade"];
  lifecycleStatus: PhysicalAssetItem["lifecycleStatus"];
  custodyStatus: PhysicalAssetItem["custodyStatus"];
  isPhysicallyAvailable: boolean;
  activeStates: AvailabilityState[];
  reservations: CalendarReservationItemDTO[];
  blocks: CalendarBlockItemDTO[];
  custodyUnavailability: CustodyUnavailabilityDTO | null;
  openIncidents: CalendarIncidentSummaryDTO[];
  timelineEntries: CalendarTimelineEntryDTO[];
  conflicts: CalendarConflictDTO[];
}

export interface AvailabilityCalendarResponseDTO {
  tenantId: string;
  startsAt: string;
  endsAt: string;
  asOf: string;
  informationalOnly: boolean;
  total: number;
  limit: number;
  offset: number;
  items: AssetCalendarRowDTO[];
}

export interface TenantBrandingDTO {
  tenantId: string;
  studioName: string;
  logoUrl: string | null;
  primaryColor: string;
  accentColor: string;
  surfaceColor: string;
  primaryForegroundColor: string;
  accentForegroundColor: string;
  surfaceForegroundColor: string;
  isDefault: boolean;
  updatedByUserId: string | null;
  updatedAt: string | null;
}

export interface ActiveSessionDTO {
  id: string;
  familyId: string;
  createdAt: string;
  lastUsedAt: string | null;
  expiresAt: string;
  userAgent: string | null;
  ipAddress: string | null;
  isCurrent: boolean;
}

export interface TenantMemberDTO {
  membershipId: string;
  tenantId: string;
  userId: string;
  email: string;
  fullName: string;
  role: "owner" | "manager" | "staff" | "cashier";
  isActive: boolean;
}

export interface StaffInviteDTO {
  id: string;
  tenantId: string;
  email: string;
  fullName: string;
  role: "owner" | "manager" | "staff" | "cashier";
  status: "pending" | "accepted" | "revoked" | "expired";
  expiresAt: string;
  createdAt: string;
  emailDeliveryStatus: string;
}

export interface MembershipAuditLogDTO {
  id: string;
  action: string;
  fromRoleCode: string | null;
  toRoleCode: string | null;
  fromIsActive: boolean | null;
  toIsActive: boolean | null;
  reason: string | null;
  createdAt: string;
}

export interface RentalPolicyVersionDTO {
  id: string;
  tenantId: string;
  policyId: string;
  versionNumber: number;
  status: "draft" | "published" | "retired";
  title: string;
  pricingMode: "per_day" | "per_session" | "per_hour";
  durationRoundingRule:
    | "ceiling_24h_block"
    | "calendar_date_span"
    | "session_block"
    | "ceiling_hour";
  sessionDurationHours: number;
  studioTimezone: string;
  reservationDepositMode: "none" | "fixed" | "percentage";
  reservationDepositFixedVnd: number | null;
  reservationDepositPercent: string | null;
  securityDepositMode: "none" | "fixed" | "percentage_asset_value";
  securityDepositFixedVnd: number | null;
  securityDepositPercent: string | null;
  rentalPrepaymentMode: "none" | "full_at_handover" | "percentage";
  rentalPrepaymentPercent: string | null;
  cancellationHandlingMode: "manual_review";
  cancellationPolicySummary: string;
  lateReturnHandlingMode: "manual_decision";
  lateReturnGraceMinutes: number;
  lateReturnPolicySummary: string;
  damageHandlingMode: "manual_inspection_charge";
  damagePolicySummary: string;
  publishedAt: string | null;
  retiredAt: string | null;
  createdAt: string;
}

export interface CurrentRentalPolicyDTO {
  tenantId: string;
  hasPublishedPolicy: boolean;
  policy: RentalPolicyVersionDTO | null;
}

export interface QuotePreviewDTO {
  tenantId: string;
  policyVersionId: string;
  policyVersionNumber: number;
  policyStatus: "draft" | "published" | "retired";
  draftOrderId: string | null;
  startsAt: string;
  endsAt: string;
  pricingMode: "per_day" | "per_session" | "per_hour";
  durationRoundingRule: string;
  billableUnits: number;
  breakdown: {
    currency: string;
    rentalChargeVnd: number;
    reservationDepositVnd: number;
    rentalPrepaymentVnd: number;
    remainingRentalBalanceVnd: number;
    refundableSecurityDepositVnd: number;
    totalDueBeforeHandoverVnd: number;
  };
  cancellationPolicySummary: string;
  lateReturnPolicySummary: string;
  damagePolicySummary: string;
  isNonFinancialPreview: boolean;
  financialMovementCreated: boolean;
  isContractAccepted: boolean;
}

export interface OrderQuoteAcceptanceDTO {
  id: string;
  quoteId: string;
  acceptedPolicyVersionId: string;
  acceptedByCustomerName: string;
  acceptanceMethod:
    | "in_studio_signature"
    | "zalo_confirmed"
    | "sms_otp_record"
    | "email_confirmation"
    | "staff_witnessed_verbal";
  evidenceReference: string;
  acceptedAt: string;
  paymentReceivedClaimed: boolean;
}

export interface OrderQuoteDTO {
  id: string;
  orderId: string;
  policyVersionId: string;
  quoteVersion: number;
  orderVersionSnapshot: number;
  quoteHash: string;
  status: "active" | "accepted" | "superseded" | "expired";
  expiresAt: string;
  billableUnits: number;
  rentalChargeVnd: number;
  reservationDepositVnd: number;
  rentalPrepaymentVnd: number;
  remainingRentalBalanceVnd: number;
  refundableSecurityDepositVnd: number;
  totalDueBeforeHandoverVnd: number;
  createdAt: string;
  acceptance: OrderQuoteAcceptanceDTO | null;
  isReservation: boolean;
  isProofOfPayment: boolean;
}

export class StudioFlowApiError extends Error {
  readonly status: number;
  readonly code: string;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

function readCookie(name: string): string | null {
  if (typeof document === "undefined") return null;
  const parts = document.cookie ? document.cookie.split("; ") : [];
  for (const part of parts) {
    const eqIdx = part.indexOf("=");
    if (eqIdx === -1) continue;
    const key = decodeURIComponent(part.slice(0, eqIdx));
    if (key === name) {
      return decodeURIComponent(part.slice(eqIdx + 1));
    }
  }
  return null;
}

export class StudioFlowClient {
  private baseUrl: string;
  private accessToken: string | null = null;
  private csrfToken: string | null = null;
  private tenantIdHeader: string | null = null;
  private refreshInFlight: Promise<{
    accessToken: string;
    expiresIn: number;
    csrfToken?: string | null;
  }> | null = null;
  private bootstrapPromise: Promise<boolean> | null = null;

  constructor(baseUrl = import.meta.env.VITE_API_BASE_URL ?? "http://127.0.0.1:8000") {
    this.baseUrl = baseUrl.replace(/\/$/, "");
  }

  setSession(accessToken: string | null, tenantIdHeader: string | null = null): void {
    this.accessToken = accessToken;
    this.tenantIdHeader = tenantIdHeader;
    if (accessToken === null) {
      this.csrfToken = null;
      this.bootstrapPromise = null;
    }
  }

  setTenantHeader(tenantIdHeader: string | null): void {
    this.tenantIdHeader = tenantIdHeader;
  }

  getCsrfToken(): string | null {
    return readCookie("sf_csrf_token") ?? this.csrfToken;
  }

  hasSessionCookieHint(): boolean {
    return Boolean(this.getCsrfToken());
  }

  async request<T>(path: string, init: RequestInit = {}, allowRefreshRetry = true): Promise<T> {
    const headers = new Headers(init.headers);
    if (!headers.has("Content-Type") && init.body) {
      headers.set("Content-Type", "application/json");
    }
    if (this.accessToken) {
      headers.set("Authorization", `Bearer ${this.accessToken}`);
    }
    if (this.tenantIdHeader) {
      headers.set("X-Tenant-Id", this.tenantIdHeader);
    }

    const res = await fetch(`${this.baseUrl}${path}`, {
      ...init,
      headers,
      credentials: "include",
    });

    if (
      res.status === 401 &&
      allowRefreshRetry &&
      this.accessToken !== null &&
      !path.startsWith("/api/v1/auth/login") &&
      !path.startsWith("/api/v1/auth/refresh") &&
      !path.startsWith("/api/v1/auth/logout")
    ) {
      const refreshed = await this.tryRefreshAccessToken();
      if (refreshed) {
        return this.request<T>(path, init, false);
      }
    }

    if (res.status === 204) {
      return undefined as T;
    }

    const data = (await res.json().catch(() => ({}))) as ApiErrorBody & T;
    if (!res.ok) {
      throw new StudioFlowApiError(
        res.status,
        data.error?.code ?? "REQUEST_FAILED",
        data.error?.message ?? `Request failed with status ${res.status}`,
      );
    }
    return data;
  }

  private async tryRefreshAccessToken(): Promise<boolean> {
    return this.refreshSession()
      .then(() => true)
      .catch(() => false);
  }

  /**
   * Deduplicated startup session bootstrap safe under React StrictMode double-mount.
   * Ensures a single HttpOnly refresh rotation runs per page load.
   */
  bootstrapSession(): Promise<boolean> {
    if (this.accessToken) {
      return Promise.resolve(true);
    }
    if (!this.hasSessionCookieHint()) {
      return Promise.resolve(false);
    }
    if (!this.bootstrapPromise) {
      this.bootstrapPromise = this.refreshSession()
        .then(() => true)
        .catch(() => {
          this.bootstrapPromise = null;
          return false;
        });
    }
    return this.bootstrapPromise;
  }

  async login(
    email: string,
    password: string,
  ): Promise<{ accessToken: string; expiresIn: number; csrfToken?: string | null }> {
    this.bootstrapPromise = null;
    const result = await this.request<{
      accessToken: string;
      expiresIn: number;
      csrfToken?: string | null;
    }>(
      "/api/v1/auth/login",
      {
        method: "POST",
        headers: { "X-Auth-Transport": "cookie" },
        body: JSON.stringify({ email, password }),
      },
      false,
    );
    this.accessToken = result.accessToken;
    this.csrfToken = result.csrfToken ?? readCookie("sf_csrf_token");
    return result;
  }

  refreshSession(): Promise<{
    accessToken: string;
    expiresIn: number;
    csrfToken?: string | null;
  }> {
    if (!this.refreshInFlight) {
      const csrf = this.getCsrfToken();
      const headers: Record<string, string> = { "X-Auth-Transport": "cookie" };
      if (csrf) {
        headers["X-CSRF-Token"] = csrf;
      }
      this.refreshInFlight = this.request<{
        accessToken: string;
        expiresIn: number;
        csrfToken?: string | null;
      }>(
        "/api/v1/auth/refresh",
        {
          method: "POST",
          headers,
        },
        false,
      )
        .then((result) => {
          this.accessToken = result.accessToken;
          this.csrfToken = result.csrfToken ?? readCookie("sf_csrf_token");
          return result;
        })
        .finally(() => {
          this.refreshInFlight = null;
        });
    }
    return this.refreshInFlight;
  }

  async logout(): Promise<void> {
    const csrf = this.getCsrfToken();
    const headers: Record<string, string> = {};
    if (csrf) {
      headers["X-CSRF-Token"] = csrf;
    }
    await this.request<void>(
      "/api/v1/auth/logout",
      {
        method: "POST",
        headers,
      },
      false,
    );
    this.setSession(null);
  }

  listActiveSessions(): Promise<ActiveSessionDTO[]> {
    return this.request("/api/v1/auth/sessions");
  }

  revokeSession(sessionId: string): Promise<void> {
    return this.request(`/api/v1/auth/sessions/${sessionId}`, { method: "DELETE" });
  }

  revokeOtherSessions(): Promise<{ revokedCount: number }> {
    return this.request("/api/v1/auth/sessions/revoke-others", { method: "POST" });
  }

  getTenantContext(): Promise<TenantContextInfo> {
    return this.request("/api/v1/tenants/current");
  }

  getCurrentBranding(): Promise<TenantBrandingDTO> {
    return this.request("/api/v1/tenants/current/branding");
  }

  updateCurrentBranding(payload: {
    studioName?: string;
    logoUrl?: string | null;
    primaryColor?: string;
    accentColor?: string;
    surfaceColor?: string;
  }): Promise<TenantBrandingDTO> {
    return this.request("/api/v1/tenants/current/branding", {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
  }

  listTenantMembers(): Promise<TenantMemberDTO[]> {
    return this.request("/api/v1/tenants/current/members");
  }

  provisionTenantMember(payload: {
    email: string;
    fullName: string;
    role: TenantMemberDTO["role"];
    initialPassword?: string;
  }): Promise<TenantMemberDTO> {
    return this.request("/api/v1/tenants/current/members", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  updateMemberRole(
    membershipId: string,
    role: TenantMemberDTO["role"],
    reason?: string,
  ): Promise<TenantMemberDTO> {
    return this.request(`/api/v1/tenants/current/members/${membershipId}/role`, {
      method: "PATCH",
      body: JSON.stringify({ role, reason }),
    });
  }

  disableMember(membershipId: string, reason?: string): Promise<TenantMemberDTO> {
    return this.request(`/api/v1/tenants/current/members/${membershipId}/disable`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    });
  }

  reactivateMember(membershipId: string, reason?: string): Promise<TenantMemberDTO> {
    return this.request(`/api/v1/tenants/current/members/${membershipId}/reactivate`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    });
  }

  listStaffInvites(): Promise<StaffInviteDTO[]> {
    return this.request("/api/v1/tenants/current/members/invites");
  }

  createStaffInvite(payload: {
    email: string;
    fullName: string;
    role: TenantMemberDTO["role"];
  }): Promise<StaffInviteDTO & { inviteToken: string }> {
    return this.request("/api/v1/tenants/current/members/invites", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  revokeStaffInvite(inviteId: string): Promise<void> {
    return this.request(`/api/v1/tenants/current/members/invites/${inviteId}`, {
      method: "DELETE",
    });
  }

  listMembershipAuditLogs(): Promise<MembershipAuditLogDTO[]> {
    return this.request("/api/v1/tenants/current/members/audit");
  }

  getCurrentRentalPolicy(): Promise<CurrentRentalPolicyDTO> {
    return this.request("/api/v1/rental-policies/current");
  }

  listRentalPolicyVersions(): Promise<RentalPolicyVersionDTO[]> {
    return this.request("/api/v1/rental-policies/versions");
  }

  createRentalPolicyDraft(payload: Record<string, unknown>): Promise<RentalPolicyVersionDTO> {
    return this.request("/api/v1/rental-policies/drafts", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  updateRentalPolicyDraft(
    versionId: string,
    payload: Record<string, unknown>,
  ): Promise<RentalPolicyVersionDTO> {
    return this.request(`/api/v1/rental-policies/drafts/${versionId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
  }

  publishRentalPolicyDraft(versionId: string): Promise<RentalPolicyVersionDTO> {
    return this.request(`/api/v1/rental-policies/drafts/${versionId}/publish`, {
      method: "POST",
    });
  }

  previewRentalQuote(payload: {
    draftOrderId?: string;
    policyVersionId?: string;
    startsAt?: string;
    endsAt?: string;
    items?: Array<{
      label: string;
      unitRateVnd: number;
      assetDeclaredValueVnd: number;
      quantity: number;
    }>;
  }): Promise<QuotePreviewDTO> {
    return this.request("/api/v1/rental-policies/quotes/preview", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  listCustomers(
    limit = 50,
    offset = 0,
    search?: string,
    signal?: AbortSignal,
  ): Promise<PaginatedResponse<CustomerItem>> {
    const params = new URLSearchParams({
      limit: String(limit),
      offset: String(offset),
    });
    const trimmed = search?.trim();
    if (trimmed) {
      params.set("search", trimmed);
    }
    return this.request(`/api/v1/customers?${params.toString()}`, { signal });
  }

  createCustomer(payload: { fullName: string; phone: string; email?: string }): Promise<CustomerItem> {
    return this.request("/api/v1/customers", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  listProducts(limit = 50, offset = 0): Promise<PaginatedResponse<ProductItem>> {
    return this.request(`/api/v1/catalog/products?limit=${limit}&offset=${offset}`);
  }

  listVariants(limit = 50, offset = 0): Promise<PaginatedResponse<VariantItem>> {
    return this.request(`/api/v1/catalog/variants?limit=${limit}&offset=${offset}`);
  }

  listAssets(limit = 50, offset = 0): Promise<PaginatedResponse<PhysicalAssetItem>> {
    return this.request(`/api/v1/inventory/assets?limit=${limit}&offset=${offset}`);
  }

  createAsset(payload: {
    assetCode: string;
    variantId?: string | null;
    sizeLabel?: string | null;
    conditionGrade?: PhysicalAssetItem["conditionGrade"];
  }): Promise<PhysicalAssetItem> {
    return this.request("/api/v1/inventory/assets", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  listOrders(limit = 50, offset = 0): Promise<PaginatedResponse<RentalOrderDTO>> {
    return this.request(`/api/v1/rental-orders?limit=${limit}&offset=${offset}`);
  }

  createDraftOrder(payload: {
    customerId: string;
    orderCode: string;
    startsAt: string;
    endsAt: string;
    notes?: string;
  }): Promise<RentalOrderDTO> {
    return this.request("/api/v1/rental-orders", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  addDraftOrderItem(
    orderId: string,
    payload: {
      expectedVersion: number;
      assetId: string;
      unitPriceSnapshotAmount?: string | null;
    },
  ): Promise<RentalOrderDTO> {
    return this.request(`/api/v1/rental-orders/${orderId}/items`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  removeDraftOrderItem(
    orderId: string,
    itemId: string,
    expectedVersion: number,
  ): Promise<RentalOrderDTO> {
    return this.request(
      `/api/v1/rental-orders/${orderId}/items/${itemId}?expectedVersion=${expectedVersion}`,
      { method: "DELETE" },
    );
  }

  confirmOrder(orderId: string, expectedVersion: number): Promise<RentalOrderDTO> {
    return this.request(`/api/v1/rental-orders/${orderId}/confirm`, {
      method: "POST",
      body: JSON.stringify({ expectedVersion }),
    });
  }

  getConfirmationEligibility(orderId: string): Promise<ConfirmationEligibilityDTO> {
    return this.request(`/api/v1/rental-orders/${orderId}/confirmation-eligibility`);
  }

  confirmOrderSandbox(
    orderId: string,
    expectedVersion: number,
    idempotencyKey?: string,
  ): Promise<RentalOrderDTO> {
    const headers: Record<string, string> = {};
    if (idempotencyKey) headers["Idempotency-Key"] = idempotencyKey;
    return this.request(`/api/v1/rental-orders/${orderId}/confirm-sandbox`, {
      method: "POST",
      headers,
      body: JSON.stringify({ expectedVersion }),
    });
  }

  handoverWholeOrder(
    orderId: string,
    notes?: string,
    idempotencyKey?: string,
  ): Promise<{ order: RentalOrderDTO }> {
    const headers: Record<string, string> = {};
    if (idempotencyKey) headers["Idempotency-Key"] = idempotencyKey;
    return this.request(`/api/v1/rental-orders/${orderId}/handover`, {
      method: "POST",
      headers,
      body: JSON.stringify({ notes: notes || null }),
    });
  }

  recordOrderReturns(
    orderId: string,
    payload: {
      cleaningDurationHours?: number;
      items: Array<{
        orderItemId: string;
        inspectionCondition: "excellent" | "good" | "fair" | "damaged" | "lost";
        inspectionNotes: string;
        evidenceReference?: string;
      }>;
    },
    idempotencyKey?: string,
  ): Promise<OrderReturnOutcomeDTO> {
    const headers: Record<string, string> = {};
    if (idempotencyKey) headers["Idempotency-Key"] = idempotencyKey;
    return this.request(`/api/v1/rental-orders/${orderId}/returns`, {
      method: "POST",
      headers,
      body: JSON.stringify(payload),
    });
  }

  listOrderQuotes(orderId: string): Promise<OrderQuoteDTO[]> {
    return this.request(`/api/v1/rental-orders/${orderId}/quotes`);
  }

  generateOrderQuote(
    orderId: string,
    payload: { expiresInHours?: number; policyVersionId?: string } = {},
  ): Promise<OrderQuoteDTO> {
    return this.request(`/api/v1/rental-orders/${orderId}/quotes`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  acceptOrderQuote(
    orderId: string,
    quoteId: string,
    payload: {
      acceptedByCustomerName: string;
      acceptanceMethod: OrderQuoteAcceptanceDTO["acceptanceMethod"];
      evidenceReference: string;
      expectedPolicyVersionId?: string;
      expectedQuoteHash?: string;
    },
  ): Promise<OrderQuoteDTO> {
    return this.request(`/api/v1/rental-orders/${orderId}/quotes/${quoteId}/accept`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  listOperationalBlocks(activeOnly = true): Promise<OperationalBlockDTO[]> {
    return this.request(`/api/v1/rental/operational-blocks?activeOnly=${activeOnly}`);
  }

  listIncidents(limit = 50, offset = 0): Promise<PaginatedResponse<IncidentDTO>> {
    return this.request(`/api/v1/rental-incidents?limit=${limit}&offset=${offset}`);
  }

  createIncident(payload: {
    assetId: string;
    incidentType: IncidentDTO["incidentType"];
    severity: IncidentDTO["severity"];
    description: string;
  }): Promise<IncidentDTO> {
    return this.request("/api/v1/rental-incidents", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  resolveIncident(incidentId: string, resolutionReason: string): Promise<IncidentDTO> {
    return this.request(`/api/v1/rental-incidents/${incidentId}/resolve`, {
      method: "POST",
      body: JSON.stringify({ resolutionReason }),
    });
  }

  completeCleaning(assetId: string): Promise<unknown> {
    return this.request(`/api/v1/rental/assets/${assetId}/cleaning-complete`, {
      method: "POST",
      body: JSON.stringify({}),
    });
  }

  markAssetAvailable(assetId: string): Promise<unknown> {
    return this.request(`/api/v1/rental/assets/${assetId}/mark-available`, {
      method: "POST",
      body: JSON.stringify({}),
    });
  }

  getAvailabilityCalendar(params: {
    startsAt: string;
    endsAt: string;
    assetId?: string;
    variantId?: string;
    limit?: number;
    offset?: number;
  }): Promise<AvailabilityCalendarResponseDTO> {
    const query = new URLSearchParams({
      startsAt: params.startsAt,
      endsAt: params.endsAt,
    });
    if (params.assetId) query.set("assetId", params.assetId);
    if (params.variantId) query.set("variantId", params.variantId);
    if (params.limit !== undefined) query.set("limit", String(params.limit));
    if (params.offset !== undefined) query.set("offset", String(params.offset));
    return this.request(`/api/v1/rental/availability/calendar?${query.toString()}`);
  }

  getOrderFinancialSummary(orderId: string): Promise<OrderFinancialSummaryDTO> {
    return this.request(`/api/v1/finance/orders/${orderId}/summary`);
  }

  recordManualReceipt(
    orderId: string,
    payload: {
      category: ManualReceiptDTO["category"];
      amountVnd: number;
      paymentMethod: ManualReceiptDTO["paymentMethod"];
      evidenceReference?: string | null;
      notes?: string | null;
    },
    idempotencyKey: string,
  ): Promise<ManualReceiptDTO> {
    return this.request(`/api/v1/finance/orders/${orderId}/receipts`, {
      method: "POST",
      headers: { "Idempotency-Key": idempotencyKey },
      body: JSON.stringify(payload),
    });
  }

  createRefundRequest(
    orderId: string,
    payload: {
      depositCategory: RefundRequestDTO["depositCategory"];
      amountVnd: number;
      reason: string;
    },
    idempotencyKey: string,
  ): Promise<RefundRequestDTO> {
    return this.request(`/api/v1/finance/orders/${orderId}/refund-requests`, {
      method: "POST",
      headers: { "Idempotency-Key": idempotencyKey },
      body: JSON.stringify(payload),
    });
  }

  approveRefundRequest(
    refundRequestId: string,
    decisionNotes: string,
  ): Promise<RefundRequestDTO> {
    return this.request(`/api/v1/finance/refund-requests/${refundRequestId}/approve`, {
      method: "POST",
      body: JSON.stringify({ decisionNotes }),
    });
  }

  rejectRefundRequest(
    refundRequestId: string,
    decisionNotes: string,
  ): Promise<RefundRequestDTO> {
    return this.request(`/api/v1/finance/refund-requests/${refundRequestId}/reject`, {
      method: "POST",
      body: JSON.stringify({ decisionNotes }),
    });
  }

  recordRefundDisbursement(
    refundRequestId: string,
    payload: {
      paymentMethod: "cash" | "bank_transfer";
      evidenceReference?: string | null;
    },
    idempotencyKey: string,
  ): Promise<RefundRequestDTO> {
    return this.request(`/api/v1/finance/refund-requests/${refundRequestId}/record`, {
      method: "POST",
      headers: { "Idempotency-Key": idempotencyKey },
      body: JSON.stringify(payload),
    });
  }

  proposeCharge(
    orderId: string,
    payload: {
      incidentId?: string | null;
      chargeType: ProposedChargeDTO["chargeType"];
      amountVnd: number;
      description: string;
      evidenceReference?: string | null;
    },
  ): Promise<ProposedChargeDTO> {
    return this.request(`/api/v1/finance/orders/${orderId}/proposed-charges`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  decideProposedCharge(
    chargeId: string,
    payload: { approve: boolean; decisionNotes: string },
    idempotencyKey: string,
  ): Promise<ProposedChargeDTO> {
    return this.request(`/api/v1/finance/proposed-charges/${chargeId}/decide`, {
      method: "POST",
      headers: { "Idempotency-Key": idempotencyKey },
      body: JSON.stringify(payload),
    });
  }

  reverseJournalEntry(
    entryId: string,
    reason: string,
    idempotencyKey: string,
  ): Promise<unknown> {
    return this.request(`/api/v1/finance/journal-entries/${entryId}/reverse`, {
      method: "POST",
      headers: { "Idempotency-Key": idempotencyKey },
      body: JSON.stringify({ reason }),
    });
  }

  allocateLiabilityToOrder(
    orderId: string,
    payload: {
      sourceCategory: "reservation_deposit" | "rental_prepayment";
      amountVnd: number;
      reason: string;
    },
    idempotencyKey: string,
  ): Promise<FinancialJournalEntryDTO> {
    return this.request(`/api/v1/finance/orders/${orderId}/allocations`, {
      method: "POST",
      headers: { "Idempotency-Key": idempotencyKey },
      body: JSON.stringify(payload),
    });
  }

  finalizeOrderSettlement(orderId: string): Promise<OrderFinancialSummaryDTO> {
    return this.request(`/api/v1/finance/orders/${orderId}/settle`, {
      method: "POST",
    });
  }

  getApiBaseUrl(): string {
    return this.baseUrl;
  }

  listPhotoAlbums(limit = 50, offset = 0): Promise<PaginatedResponse<PhotoAlbumDTO>> {
    return this.request(`/api/v1/photo-albums?limit=${limit}&offset=${offset}`);
  }

  getPhotoAlbum(albumId: string): Promise<PhotoAlbumDTO> {
    return this.request(`/api/v1/photo-albums/${albumId}`);
  }

  createPhotoAlbum(payload: {
    customerId: string;
    title: string;
    description?: string | null;
    allowFullResDownload?: boolean;
  }): Promise<PhotoAlbumDTO> {
    return this.request("/api/v1/photo-albums", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  updatePhotoAlbum(
    albumId: string,
    payload: {
      title?: string;
      description?: string | null;
      allowFullResDownload?: boolean;
    },
  ): Promise<PhotoAlbumDTO> {
    return this.request(`/api/v1/photo-albums/${albumId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
  }

  async uploadPhotoAsset(
    albumId: string,
    file: File,
    options: { isCustomerVisible?: boolean; allowDownload?: boolean } = {},
  ): Promise<PhotoAssetDTO> {
    const formData = new FormData();
    formData.append("file", file);
    formData.append("isCustomerVisible", String(options.isCustomerVisible ?? true));
    formData.append("allowDownload", String(options.allowDownload ?? true));

    const headers: Record<string, string> = {};
    if (this.accessToken) {
      headers.Authorization = `Bearer ${this.accessToken}`;
    }
    if (this.tenantIdHeader) {
      headers["X-Tenant-Id"] = this.tenantIdHeader;
    }

    const res = await fetch(`${this.baseUrl}/api/v1/photo-albums/${albumId}/assets`, {
      method: "POST",
      headers,
      body: formData,
      credentials: "include",
    });
    if (!res.ok) {
      const payload = (await res.json().catch(() => null)) as
        | { error?: { message?: string } }
        | null;
      throw new Error(payload?.error?.message ?? `Photo upload failed (${res.status}).`);
    }
    return (await res.json()) as PhotoAssetDTO;
  }

  deletePhotoAsset(albumId: string, assetId: string): Promise<void> {
    return this.request(`/api/v1/photo-albums/${albumId}/assets/${assetId}`, {
      method: "DELETE",
    });
  }

  publishPhotoAlbum(albumId: string): Promise<PhotoAlbumDTO> {
    return this.request(`/api/v1/photo-albums/${albumId}/publish`, {
      method: "POST",
    });
  }

  archivePhotoAlbum(albumId: string): Promise<PhotoAlbumDTO> {
    return this.request(`/api/v1/photo-albums/${albumId}/archive`, {
      method: "POST",
    });
  }

  createAlbumAccessLink(
    albumId: string,
    payload: { label?: string | null; expiresInHours?: number; allowDownload?: boolean },
  ): Promise<CreatedAccessLinkDTO> {
    return this.request(`/api/v1/photo-albums/${albumId}/access-links`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  revokeAlbumAccessLink(albumId: string, grantId: string): Promise<PhotoAlbumAccessGrantDTO> {
    return this.request(`/api/v1/photo-albums/${albumId}/access-links/${grantId}/revoke`, {
      method: "POST",
    });
  }

  // Batch P9: Studio Booking & Resource Scheduling
  listStudioResources(options?: {
    resourceType?: StudioResourceType;
    activeOnly?: boolean;
  }): Promise<StudioResourceDTO[]> {
    const params = new URLSearchParams();
    if (options?.resourceType) params.set("resourceType", options.resourceType);
    if (options?.activeOnly) params.set("activeOnly", "true");
    const qs = params.toString();
    return this.request(`/api/v1/studio/resources${qs ? `?${qs}` : ""}`);
  }

  createStudioResource(payload: {
    resourceType: StudioResourceType;
    code: string;
    name: string;
    notes?: string | null;
    staffUserId?: string | null;
  }): Promise<StudioResourceDTO> {
    return this.request("/api/v1/studio/resources", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  createStudioResourceUnavailability(
    resourceId: string,
    payload: {
      reasonType: "leave" | "maintenance" | "studio_closure" | "other";
      startsAt: string;
      endsAt: string;
      notes?: string | null;
    },
  ): Promise<StudioUnavailabilityDTO> {
    return this.request(`/api/v1/studio/resources/${resourceId}/unavailability`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  listStudioBookings(options?: {
    status?: StudioBookingStatus;
    resourceId?: string;
    limit?: number;
    offset?: number;
  }): Promise<PaginatedResponse<StudioBookingDTO>> {
    const params = new URLSearchParams();
    if (options?.status) params.set("status", options.status);
    if (options?.resourceId) params.set("resourceId", options.resourceId);
    params.set("limit", String(options?.limit ?? 50));
    params.set("offset", String(options?.offset ?? 0));
    return this.request(`/api/v1/studio/bookings?${params.toString()}`);
  }

  createStudioBooking(payload: {
    customerId: string;
    bookingCode: string;
    sessionType: string;
    startsAt: string;
    endsAt: string;
    studioTimezone?: string;
    notes?: string | null;
    assignments: Array<{ resourceId: string; roleLabel?: string | null }>;
  }): Promise<StudioBookingDTO> {
    return this.request("/api/v1/studio/bookings", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  updateStudioBooking(
    bookingId: string,
    payload: {
      expectedVersion: number;
      sessionType?: string;
      startsAt?: string;
      endsAt?: string;
      studioTimezone?: string;
      notes?: string | null;
      assignments?: Array<{ resourceId: string; roleLabel?: string | null }>;
    },
  ): Promise<StudioBookingDTO> {
    return this.request(`/api/v1/studio/bookings/${bookingId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
  }

  confirmStudioBooking(bookingId: string, expectedVersion: number): Promise<StudioBookingDTO> {
    return this.request(`/api/v1/studio/bookings/${bookingId}/confirm`, {
      method: "POST",
      body: JSON.stringify({ expectedVersion }),
    });
  }

  cancelStudioBooking(
    bookingId: string,
    expectedVersion: number,
    reason: string,
  ): Promise<StudioBookingDTO> {
    return this.request(`/api/v1/studio/bookings/${bookingId}/cancel`, {
      method: "POST",
      body: JSON.stringify({ expectedVersion, reason }),
    });
  }

  completeStudioBooking(bookingId: string, expectedVersion: number): Promise<StudioBookingDTO> {
    return this.request(`/api/v1/studio/bookings/${bookingId}/complete`, {
      method: "POST",
      body: JSON.stringify({ expectedVersion }),
    });
  }

  getStudioAvailability(options: {
    startsAt: string;
    endsAt: string;
    resourceType?: StudioResourceType;
    resourceId?: string;
    signal?: AbortSignal;
  }): Promise<StudioAvailabilityCalendarDTO> {
    const params = new URLSearchParams({
      startsAt: options.startsAt,
      endsAt: options.endsAt,
    });
    if (options.resourceType) params.set("resourceType", options.resourceType);
    if (options.resourceId) params.set("resourceId", options.resourceId);
    return this.request(`/api/v1/studio/availability?${params.toString()}`, {
      signal: options.signal,
    });
  }

  // Batch P10-A: Studio Service Packages
  listServicePackages(options?: {
    status?: ServicePackageStatus;
    category?: ServicePackageCategory;
    limit?: number;
    offset?: number;
  }): Promise<PaginatedResponse<ServicePackageDTO>> {
    const params = new URLSearchParams();
    if (options?.status) params.set("status", options.status);
    if (options?.category) params.set("category", options.category);
    params.set("limit", String(options?.limit ?? 50));
    params.set("offset", String(options?.offset ?? 0));
    return this.request(`/api/v1/studio/packages?${params.toString()}`);
  }

  createServicePackage(payload: {
    code: string;
    name: string;
    category: ServicePackageCategory;
    description?: string | null;
    customerDescription?: string | null;
    plannedDurationMinutes: number;
    requiredSessionsCount?: number;
    includedEditedPhotosCount: number;
    includedDeliveredPhotosCount: number;
    includesMakeup?: boolean;
    includesCostumeRental?: boolean;
    costumeAllowanceCount?: number;
    referencePriceVnd: number;
    notes?: string | null;
    items: ServicePackageItemInputDTO[];
  }): Promise<ServicePackageDTO> {
    return this.request("/api/v1/studio/packages", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  createNextPackageDraft(packageId: string): Promise<ServicePackageVersionDTO> {
    return this.request(`/api/v1/studio/packages/${packageId}/drafts`, {
      method: "POST",
    });
  }

  updateServicePackageDraft(
    packageId: string,
    versionId: string,
    payload: {
      expectedVersion: number;
      name?: string;
      description?: string | null;
      customerDescription?: string | null;
      plannedDurationMinutes?: number;
      includedEditedPhotosCount?: number;
      includedDeliveredPhotosCount?: number;
      includesMakeup?: boolean;
      includesCostumeRental?: boolean;
      costumeAllowanceCount?: number;
      referencePriceVnd?: number;
      items?: ServicePackageItemInputDTO[];
    },
  ): Promise<ServicePackageDTO> {
    return this.request(`/api/v1/studio/packages/${packageId}/versions/${versionId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
  }

  publishServicePackageVersion(
    packageId: string,
    versionId: string,
  ): Promise<ServicePackageDTO> {
    return this.request(`/api/v1/studio/packages/${packageId}/versions/${versionId}/publish`, {
      method: "POST",
    });
  }

  archiveServicePackage(packageId: string): Promise<ServicePackageDTO> {
    return this.request(`/api/v1/studio/packages/${packageId}/archive`, {
      method: "POST",
    });
  }

  previewServicePackage(
    packageId: string,
    versionId?: string,
  ): Promise<ServicePackagePreviewDTO> {
    const qs = versionId ? `?versionId=${versionId}` : "";
    return this.request(`/api/v1/studio/packages/${packageId}/preview${qs}`);
  }

  // Batch P10-B + MVP v0.3: Studio Service Bookings (with optional half-open date-range overlap)
  listServiceBookings(options?: {
    status?: ServiceBookingStatus;
    startsAt?: string;
    endsAt?: string;
    limit?: number;
    offset?: number;
    signal?: AbortSignal;
  }): Promise<PaginatedResponse<ServiceBookingDTO>> {
    const params = new URLSearchParams();
    if (options?.status) params.set("status", options.status);
    if (options?.startsAt) params.set("startsAt", options.startsAt);
    if (options?.endsAt) params.set("endsAt", options.endsAt);
    params.set("limit", String(options?.limit ?? 50));
    params.set("offset", String(options?.offset ?? 0));
    return this.request(`/api/v1/studio/service-bookings?${params.toString()}`, {
      signal: options?.signal,
    });
  }

  createServiceBooking(
    payload: {
      bookingCode: string;
      customerId: string;
      packageVersionId: string;
      linkedRentalOrderId?: string | null;
      notes?: string | null;
      sessions: Array<{
        startsAt: string;
        endsAt: string;
        studioTimezone?: string;
        notes?: string | null;
        assignments: Array<{ resourceId: string; roleLabel?: string | null }>;
      }>;
    },
    idempotencyKey?: string,
  ): Promise<ServiceBookingDTO> {
    const headers: Record<string, string> = {};
    if (idempotencyKey) headers["Idempotency-Key"] = idempotencyKey;
    return this.request("/api/v1/studio/service-bookings", {
      method: "POST",
      headers,
      body: JSON.stringify(payload),
    });
  }

  confirmServiceBooking(
    serviceBookingId: string,
    expectedVersion: number,
    idempotencyKey?: string,
  ): Promise<ServiceBookingDTO> {
    const headers: Record<string, string> = {};
    if (idempotencyKey) headers["Idempotency-Key"] = idempotencyKey;
    return this.request(`/api/v1/studio/service-bookings/${serviceBookingId}/confirm`, {
      method: "POST",
      headers,
      body: JSON.stringify({ expectedVersion }),
    });
  }

  rescheduleServiceBookingSession(
    serviceBookingId: string,
    payload: {
      expectedVersion: number;
      sessionLinkId: string;
      reason: string;
      newStartsAt: string;
      newEndsAt: string;
      studioTimezone?: string;
      assignments: Array<{ resourceId: string; roleLabel?: string | null }>;
    },
    idempotencyKey?: string,
  ): Promise<ServiceBookingDTO> {
    const headers: Record<string, string> = {};
    if (idempotencyKey) headers["Idempotency-Key"] = idempotencyKey;
    return this.request(`/api/v1/studio/service-bookings/${serviceBookingId}/reschedule`, {
      method: "POST",
      headers,
      body: JSON.stringify(payload),
    });
  }

  cancelServiceBooking(
    serviceBookingId: string,
    expectedVersion: number,
    reason: string,
  ): Promise<ServiceBookingDTO> {
    return this.request(`/api/v1/studio/service-bookings/${serviceBookingId}/cancel`, {
      method: "POST",
      body: JSON.stringify({ expectedVersion, reason }),
    });
  }

  completeServiceBookingSession(
    serviceBookingId: string,
    studioBookingId: string,
    expectedVersion: number,
  ): Promise<ServiceBookingDTO> {
    return this.request(
      `/api/v1/studio/service-bookings/${serviceBookingId}/sessions/${studioBookingId}/complete`,
      {
        method: "POST",
        body: JSON.stringify({ expectedVersion }),
      },
    );
  }

  // Batch P10-C: Photo Production Workflow
  listProductionJobs(options?: {
    status?: PhotoProductionStatus;
    limit?: number;
    offset?: number;
  }): Promise<PaginatedResponse<PhotoProductionJobDTO>> {
    const params = new URLSearchParams();
    if (options?.status) params.set("status", options.status);
    params.set("limit", String(options?.limit ?? 50));
    params.set("offset", String(options?.offset ?? 0));
    return this.request(`/api/v1/studio/production-jobs?${params.toString()}`);
  }

  createProductionJob(payload: {
    serviceBookingId: string;
    assignedStaffUserId?: string | null;
    notes?: string | null;
  }): Promise<PhotoProductionJobDTO> {
    return this.request("/api/v1/studio/production-jobs", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  updateProductionJob(
    jobId: string,
    payload: {
      expectedVersion: number;
      assignedStaffUserId?: string | null;
      editedPhotosCompletedCount?: number;
      notes?: string | null;
    },
  ): Promise<PhotoProductionJobDTO> {
    return this.request(`/api/v1/studio/production-jobs/${jobId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
  }

  linkProductionAlbum(
    jobId: string,
    expectedVersion: number,
    photoAlbumId: string,
  ): Promise<PhotoProductionJobDTO> {
    return this.request(`/api/v1/studio/production-jobs/${jobId}/link-album`, {
      method: "POST",
      body: JSON.stringify({ expectedVersion, photoAlbumId }),
    });
  }

  transitionProductionStatus(
    jobId: string,
    expectedVersion: number,
    targetStatus: PhotoProductionStatus,
    notes?: string | null,
  ): Promise<PhotoProductionJobDTO> {
    return this.request(`/api/v1/studio/production-jobs/${jobId}/transition`, {
      method: "POST",
      body: JSON.stringify({ expectedVersion, targetStatus, notes: notes || null }),
    });
  }

  reopenProductionJob(
    jobId: string,
    expectedVersion: number,
    reason: string,
  ): Promise<PhotoProductionJobDTO> {
    return this.request(`/api/v1/studio/production-jobs/${jobId}/reopen`, {
      method: "POST",
      body: JSON.stringify({ expectedVersion, reason }),
    });
  }

  recordProductionDelivery(
    jobId: string,
    expectedVersion: number,
    deliveryNotes?: string | null,
  ): Promise<PhotoProductionJobDTO> {
    return this.request(`/api/v1/studio/production-jobs/${jobId}/deliver`, {
      method: "POST",
      body: JSON.stringify({ expectedVersion, deliveryNotes: deliveryNotes || null }),
    });
  }

  addProductionTask(
    jobId: string,
    payload: {
      title: string;
      taskType: "culling" | "retouching" | "color_grading" | "qa_review" | "album_prep" | "other";
      assignedStaffUserId?: string | null;
    },
  ): Promise<PhotoProductionTaskDTO> {
    return this.request(`/api/v1/studio/production-jobs/${jobId}/tasks`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  updateProductionTask(
    jobId: string,
    taskId: string,
    status: "todo" | "in_progress" | "done",
  ): Promise<PhotoProductionTaskDTO> {
    return this.request(`/api/v1/studio/production-jobs/${jobId}/tasks/${taskId}`, {
      method: "PATCH",
      body: JSON.stringify({ status }),
    });
  }

  // Batch P12-B: Public one-time staff invite acceptance (verified route: /api/v1/tenants/invites/accept)
  async acceptStaffInvite(payload: {
    inviteToken: string;
    password: string;
    fullName?: string;
  }): Promise<TenantMemberDTO> {
    const res = await fetch(`${this.baseUrl}/api/v1/tenants/invites/accept`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) {
      let message = `Request failed (${res.status})`;
      try {
        const errBody = (await res.json()) as ApiErrorBody;
        if (errBody.error?.message) {
          message = errBody.error.message;
        }
      } catch {
        // Ignore non-JSON error
      }
      throw new Error(message);
    }
    return (await res.json()) as TenantMemberDTO;
  }

  // Batch P11-A: Notifications
  listInAppNotifications(options?: {
    unreadOnly?: boolean;
    limit?: number;
    offset?: number;
  }): Promise<InAppNotificationFeedDTO> {
    const params = new URLSearchParams();
    if (options?.unreadOnly) params.set("unreadOnly", "true");
    params.set("limit", String(options?.limit ?? 50));
    params.set("offset", String(options?.offset ?? 0));
    return this.request(`/api/v1/notifications/in-app?${params.toString()}`);
  }

  markNotificationRead(deliveryId: string): Promise<NotificationDeliveryDTO> {
    return this.request(`/api/v1/notifications/in-app/${deliveryId}/read`, {
      method: "POST",
    });
  }

  getNotificationPreferences(): Promise<NotificationPreferenceDTO[]> {
    return this.request("/api/v1/notifications/preferences");
  }

  updateNotificationPreferences(
    preferences: Array<{
      eventType: NotificationEventType;
      inAppEnabled: boolean;
      emailEnabled: boolean;
    }>,
  ): Promise<NotificationPreferenceDTO[]> {
    return this.request("/api/v1/notifications/preferences", {
      method: "PUT",
      body: JSON.stringify({ preferences }),
    });
  }

  listNotificationOutbox(options?: {
    status?: string;
    limit?: number;
    offset?: number;
  }): Promise<PaginatedResponse<NotificationOutboxEventDTO>> {
    const params = new URLSearchParams();
    if (options?.status) params.set("status", options.status);
    params.set("limit", String(options?.limit ?? 50));
    params.set("offset", String(options?.offset ?? 0));
    return this.request(`/api/v1/notifications/outbox?${params.toString()}`);
  }

  listNotificationDeliveries(options?: {
    limit?: number;
    offset?: number;
  }): Promise<PaginatedResponse<NotificationDeliveryDTO>> {
    const params = new URLSearchParams();
    params.set("limit", String(options?.limit ?? 50));
    params.set("offset", String(options?.offset ?? 0));
    return this.request(`/api/v1/notifications/deliveries?${params.toString()}`);
  }

  resendNotificationOutboxEvent(eventId: string): Promise<NotificationOutboxEventDTO> {
    return this.request(`/api/v1/notifications/outbox/${eventId}/resend`, {
      method: "POST",
    });
  }

  processNotificationOutbox(batchSize = 20): Promise<ProcessOutboxResultDTO> {
    return this.request(`/api/v1/notifications/worker/process?batchSize=${batchSize}`, {
      method: "POST",
    });
  }

  scanOperationalReminders(expiringWithinHours = 48): Promise<{
    enqueuedExpiringAlbumLinks: number;
    enqueuedOverdueRentals: number;
  }> {
    return this.request(
      `/api/v1/studio/notifications/scan-reminders?expiringWithinHours=${expiringWithinHours}`,
      { method: "POST" },
    );
  }

  // Batch P11-B: Studio Operations Analytics
  getOperationsAnalyticsOverview(options?: {
    startDate?: string;
    endDate?: string;
    timezone?: string;
    workingHoursPerDay?: number;
    resourceType?: string;
  }): Promise<OperationsOverviewDTO> {
    const params = new URLSearchParams();
    if (options?.startDate) params.set("startDate", options.startDate);
    if (options?.endDate) params.set("endDate", options.endDate);
    if (options?.timezone) params.set("timezone", options.timezone);
    if (options?.workingHoursPerDay) {
      params.set("workingHoursPerDay", String(options.workingHoursPerDay));
    }
    if (options?.resourceType) params.set("resourceType", options.resourceType);
    const qs = params.toString();
    return this.request(`/api/v1/analytics/overview${qs ? `?${qs}` : ""}`);
  }

  // Batch C1: Owner Public Studio Website Management
  getPublicSiteProfile(): Promise<OwnerPublicStudioProfileDTO> {
    return this.request("/api/v1/public-site/profile");
  }

  updatePublicSiteProfile(
    payload: UpdatePublicStudioProfilePayload,
  ): Promise<OwnerPublicStudioProfileDTO> {
    return this.request("/api/v1/public-site/profile", {
      method: "PUT",
      body: JSON.stringify(payload),
    });
  }

  publishPublicSite(): Promise<OwnerPublicStudioProfileDTO> {
    return this.request("/api/v1/public-site/publish", { method: "POST" });
  }

  unpublishPublicSite(): Promise<OwnerPublicStudioProfileDTO> {
    return this.request("/api/v1/public-site/unpublish", { method: "POST" });
  }

  getPublicSitePreview(): Promise<PublicStudioSiteDTO> {
    return this.request("/api/v1/public-site/preview");
  }

  listPublicPortfolioAssets(): Promise<OwnerPortfolioAssetDTO[]> {
    return this.request("/api/v1/public-site/assets");
  }

  async uploadPublicPortfolioAsset(
    file: File,
    options: {
      title?: string;
      caption?: string;
      category?: string;
      altText?: string;
      isPublished?: boolean;
      displayOrder?: number;
    } = {},
  ): Promise<OwnerPortfolioAssetDTO> {
    const formData = new FormData();
    formData.append("file", file);
    if (options.title) formData.append("title", options.title);
    if (options.caption) formData.append("caption", options.caption);
    if (options.category) formData.append("category", options.category);
    if (options.altText) formData.append("altText", options.altText);
    formData.append("isPublished", String(options.isPublished ?? false));
    formData.append("displayOrder", String(options.displayOrder ?? 0));

    const headers: Record<string, string> = {};
    if (this.accessToken) {
      headers.Authorization = `Bearer ${this.accessToken}`;
    }
    if (this.tenantIdHeader) {
      headers["X-Tenant-Id"] = this.tenantIdHeader;
    }
    const res = await fetch(`${this.baseUrl}/api/v1/public-site/assets`, {
      method: "POST",
      headers,
      credentials: "include",
      body: formData,
    });
    if (!res.ok) {
      let message = `Upload failed (${res.status})`;
      try {
        const errBody = (await res.json()) as ApiErrorBody;
        if (errBody.error?.message) message = errBody.error.message;
      } catch {
        // Ignore non-JSON body
      }
      throw new Error(message);
    }
    return (await res.json()) as OwnerPortfolioAssetDTO;
  }

  updatePublicPortfolioAsset(
    assetId: string,
    payload: {
      title?: string | null;
      caption?: string | null;
      category?: string | null;
      altText?: string;
      isPublished?: boolean;
      displayOrder?: number;
    },
  ): Promise<OwnerPortfolioAssetDTO> {
    return this.request(`/api/v1/public-site/assets/${assetId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
  }

  deletePublicPortfolioAsset(assetId: string): Promise<void> {
    return this.request(`/api/v1/public-site/assets/${assetId}`, {
      method: "DELETE",
    });
  }

  async fetchOwnerPortfolioImageBlobUrl(relativeUrl: string): Promise<string> {
    const url = relativeUrl.startsWith("http") ? relativeUrl : `${this.baseUrl}${relativeUrl}`;
    const headers: Record<string, string> = {};
    if (this.accessToken) {
      headers.Authorization = `Bearer ${this.accessToken}`;
    }
    if (this.tenantIdHeader) {
      headers["X-Tenant-Id"] = this.tenantIdHeader;
    }
    const res = await fetch(url, {
      method: "GET",
      headers,
      credentials: "include",
    });
    if (!res.ok) {
      throw new Error(`Failed to load preview image (${res.status})`);
    }
    const blob = await res.blob();
    return URL.createObjectURL(blob);
  }

  listOwnerPublicServices(): Promise<OwnerPublicServiceListingDTO[]> {
    return this.request("/api/v1/public-site/services");
  }

  upsertOwnerPublicService(
    packageId: string,
    payload: {
      publicSlug?: string;
      isPublished: boolean;
      showReferencePrice: boolean;
      publicTitle?: string | null;
      publicDescription?: string | null;
      coverAssetId?: string | null;
      displayOrder?: number;
    },
  ): Promise<OwnerPublicServiceListingDTO> {
    return this.request(`/api/v1/public-site/services/${packageId}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    });
  }

  // Batch C2: Studio Booking Inquiries Inbox & Conversion
  listBookingInquiries(options?: {
    status?: string;
    search?: string;
    limit?: number;
    offset?: number;
    signal?: AbortSignal;
  }): Promise<StaffBookingInquiryListDTO> {
    const params = new URLSearchParams();
    if (options?.status && options.status !== "all") params.set("status", options.status);
    if (options?.search && options.search.trim()) params.set("search", options.search.trim());
    params.set("limit", String(options?.limit ?? 50));
    params.set("offset", String(options?.offset ?? 0));
    return this.request(`/api/v1/studio/inquiries?${params.toString()}`, {
      signal: options?.signal,
    });
  }

  getBookingInquiryDetail(inquiryId: string): Promise<StaffBookingInquiryDTO> {
    return this.request(`/api/v1/studio/inquiries/${inquiryId}`);
  }

  updateBookingInquiry(
    inquiryId: string,
    payload: {
      expectedVersion: number;
      status?: "new" | "contacting" | "rejected" | "cancelled";
      assignedStaffUserId?: string | null;
      consultationNotes?: string | null;
      rejectionReason?: string | null;
    },
  ): Promise<StaffBookingInquiryDTO> {
    return this.request(`/api/v1/studio/inquiries/${inquiryId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
  }

  convertBookingInquiryToDraft(
    inquiryId: string,
    payload: {
      expectedVersion: number;
      existingCustomerId?: string | null;
      packageVersionId?: string | null;
      bookingCode?: string | null;
      startsAt: string;
      endsAt: string;
      studioTimezone?: string;
      notes?: string | null;
    },
    idempotencyKey: string,
  ): Promise<ConvertInquiryToDraftBookingDTO> {
    return this.request(`/api/v1/studio/inquiries/${inquiryId}/convert`, {
      method: "POST",
      headers: { "Idempotency-Key": idempotencyKey },
      body: JSON.stringify(payload),
    });
  }

  // Batch C3: Staff Customer Journey Portal Access & Customer Preparation
  getBookingJourneyAccess(bookingId: string): Promise<BookingJourneyAccessOverviewDTO> {
    return this.request(`/api/v1/studio/service-bookings/${bookingId}/journey-access`);
  }

  createBookingJourneyAccess(
    bookingId: string,
    payload: { label?: string | null; expiresInDays?: number; replaceActive?: boolean },
  ): Promise<CreatedJourneyAccessGrantDTO> {
    return this.request(`/api/v1/studio/service-bookings/${bookingId}/journey-access`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  revokeBookingJourneyAccess(
    bookingId: string,
    grantId: string,
  ): Promise<JourneyAccessGrantDTO> {
    return this.request(
      `/api/v1/studio/service-bookings/${bookingId}/journey-access/${grantId}/revoke`,
      { method: "POST" },
    );
  }

  replaceBookingJourneyAccess(
    bookingId: string,
    grantId: string,
    payload: { label?: string | null; expiresInDays?: number },
  ): Promise<CreatedJourneyAccessGrantDTO> {
    return this.request(
      `/api/v1/studio/service-bookings/${bookingId}/journey-access/${grantId}/replace`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      },
    );
  }

  updateBookingCustomerPreparation(
    bookingId: string,
    customerPreparationNotes: string | null,
  ): Promise<BookingJourneyAccessOverviewDTO> {
    return this.request(`/api/v1/studio/service-bookings/${bookingId}/customer-preparation`, {
      method: "PATCH",
      body: JSON.stringify({ customerPreparationNotes }),
    });
  }

  authorizeJourneyAlbumAccess(
    bookingId: string,
    grantId: string,
    payload: { allowDownload?: boolean; expiresInHours?: number } = {},
  ): Promise<JourneyAccessGrantDTO> {
    return this.request(
      `/api/v1/studio/service-bookings/${bookingId}/journey-access/${grantId}/authorize-album`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      },
    );
  }

  revokeJourneyAlbumAccess(
    bookingId: string,
    grantId: string,
  ): Promise<JourneyAccessGrantDTO> {
    return this.request(
      `/api/v1/studio/service-bookings/${bookingId}/journey-access/${grantId}/revoke-album`,
      { method: "POST" },
    );
  }

  // Batch C4: Owner Public Costume Catalog & Staff Rental Inquiries
  listOwnerPublicCostumes(): Promise<OwnerPublicCostumeListingDTO[]> {
    return this.request("/api/v1/public-site/costumes");
  }

  upsertOwnerPublicCostume(
    productId: string,
    payload: UpsertPublicCostumeListingPayload,
  ): Promise<OwnerPublicCostumeListingDTO> {
    return this.request(`/api/v1/public-site/costumes/${productId}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    });
  }

  listRentalInquiries(options?: {
    status?: string;
    search?: string;
    limit?: number;
    offset?: number;
  }): Promise<StaffRentalInquiryListDTO> {
    const params = new URLSearchParams();
    if (options?.status) params.set("status", options.status);
    if (options?.search) params.set("search", options.search);
    if (options?.limit) params.set("limit", String(options.limit));
    if (options?.offset) params.set("offset", String(options.offset));
    const qs = params.toString();
    return this.request(`/api/v1/rental/inquiries${qs ? `?${qs}` : ""}`);
  }

  getRentalInquiryDetail(inquiryId: string): Promise<StaffRentalInquiryDTO> {
    return this.request(`/api/v1/rental/inquiries/${inquiryId}`);
  }

  updateRentalInquiry(
    inquiryId: string,
    payload: {
      expectedVersion: number;
      status?: "new" | "contacting" | "rejected" | "cancelled";
      assignedStaffUserId?: string | null;
      consultationNotes?: string | null;
      rejectionReason?: string | null;
    },
  ): Promise<StaffRentalInquiryDTO> {
    return this.request(`/api/v1/rental/inquiries/${inquiryId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
  }

  convertRentalInquiryToDraftOrder(
    inquiryId: string,
    payload: {
      expectedVersion: number;
      existingCustomerId?: string | null;
      startsAt: string;
      endsAt: string;
      assetIds: string[];
      notes?: string | null;
    },
    idempotencyKey: string,
  ): Promise<ConvertRentalInquiryToDraftOrderDTO> {
    return this.request(`/api/v1/rental/inquiries/${inquiryId}/convert-to-draft-order`, {
      method: "POST",
      headers: { "Idempotency-Key": idempotencyKey },
      body: JSON.stringify(payload),
    });
  }
}

export interface FinancialJournalLineDTO {
  id: string;
  journalEntryId: string;
  accountId: string;
  accountCode: string;
  accountName: string;
  orderId: string | null;
  lineIndex: number;
  direction: "debit" | "credit";
  amountVnd: number;
  financialCategory: string;
  memo: string | null;
}

export interface FinancialJournalEntryDTO {
  id: string;
  tenantId: string;
  orderId: string | null;
  entryNumber: string;
  operationType: string;
  businessReference: string;
  verificationStatus:
    | "internal_obligation"
    | "manually_recorded_unverified"
    | "verified_external";
  currency: string;
  totalDebitVnd: number;
  totalCreditVnd: number;
  description: string;
  postedByUserId: string;
  postedAt: string;
  reversedByEntryId: string | null;
  reversesEntryId: string | null;
  lines: FinancialJournalLineDTO[];
}

export interface ManualReceiptDTO {
  id: string;
  tenantId: string;
  orderId: string;
  journalEntryId: string;
  category: "reservation_deposit" | "rental_prepayment" | "security_deposit";
  amountVnd: number;
  paymentMethod: "cash" | "bank_transfer";
  evidenceReference: string | null;
  verificationStatus: "manually_recorded_unverified";
  idempotencyKey: string;
  notes: string | null;
  recordedByUserId: string;
  recordedAt: string;
  isReversed: boolean;
}

export interface RefundRequestDTO {
  id: string;
  tenantId: string;
  orderId: string;
  depositCategory: "reservation_deposit" | "rental_prepayment" | "security_deposit";
  amountVnd: number;
  status: "requested" | "approved" | "rejected" | "recorded_as_refunded";
  reason: string;
  requestedByUserId: string;
  requestedAt: string;
  decidedByUserId: string | null;
  decidedAt: string | null;
  decisionNotes: string | null;
  recordedByUserId: string | null;
  recordedAt: string | null;
  paymentMethod: "cash" | "bank_transfer" | null;
  evidenceReference: string | null;
  journalEntryId: string | null;
}

export interface ProposedChargeDTO {
  id: string;
  tenantId: string;
  orderId: string;
  incidentId: string | null;
  chargeType: "damage_charge" | "late_charge";
  amountVnd: number;
  status: "proposed" | "approved" | "rejected";
  description: string;
  evidenceReference: string | null;
  proposedByUserId: string;
  proposedAt: string;
  decidedByUserId: string | null;
  decidedAt: string | null;
  decisionNotes: string | null;
  journalEntryId: string | null;
}

export interface OrderFinancialSummaryDTO {
  orderId: string;
  orderCode: string;
  orderOperationalStatus: string;
  financialSettlementStatus: "pending_settlement" | "settled";
  currency: string;
  sandboxFinanceEnabled: boolean;
  externalPaymentVerificationSupported: boolean;
  rentalChargeDueVnd: number;
  reservationDepositDueVnd: number;
  rentalPrepaymentDueVnd: number;
  securityDepositDueVnd: number;
  approvedDamageChargesVnd: number;
  approvedLateChargesVnd: number;
  reservationDepositReceivedVnd: number;
  rentalPrepaymentReceivedVnd: number;
  securityDepositReceivedVnd: number;
  totalRecordedReceivedVnd: number;
  reservationDepositRefundedVnd: number;
  rentalPrepaymentRefundedVnd: number;
  securityDepositRefundedVnd: number;
  totalRecordedRefundedVnd: number;
  reservationDepositAllocatedVnd: number;
  rentalPrepaymentAppliedVnd: number;
  totalAllocatedToArVnd: number;
  reservationDepositRefundableVnd: number;
  rentalPrepaymentRefundableVnd: number;
  securityDepositRefundableVnd: number;
  totalRefundableVnd: number;
  outstandingRentalObligationVnd: number;
  pendingRefundRequestsCount: number;
  pendingProposedChargesCount: number;
  openIncidentsCount: number;
  canSettle: boolean;
  settlementBlockers: string[];
  receipts: ManualReceiptDTO[];
  refundRequests: RefundRequestDTO[];
  proposedCharges: ProposedChargeDTO[];
  movements: FinancialJournalEntryDTO[];
}

export interface PhotoAssetDTO {
  id: string;
  tenantId: string;
  albumId: string;
  displayFilename: string;
  detectedMimeType: string;
  width: number;
  height: number;
  byteSize: number;
  sha256Checksum: string;
  isCustomerVisible: boolean;
  allowDownload: boolean;
  sortOrder: number;
  uploadedByUserId: string;
  createdAt: string;
}

export interface PhotoAlbumAccessGrantDTO {
  id: string;
  tenantId: string;
  albumId: string;
  label: string | null;
  allowDownload: boolean;
  expiresAt: string;
  revokedAt: string | null;
  createdByUserId: string;
  createdAt: string;
  lastAccessedAt: string | null;
  isActive: boolean;
}

export interface CreatedAccessLinkDTO {
  grant: PhotoAlbumAccessGrantDTO;
  accessToken: string;
  portalPath: string;
}

export interface PhotoDeliveryEventDTO {
  id: string;
  albumId: string;
  assetId: string | null;
  accessTokenId: string | null;
  eventType: string;
  actorType: "staff" | "customer";
  actorUserId: string | null;
  details: string | null;
  occurredAt: string;
}

export interface PhotoAlbumDTO {
  id: string;
  tenantId: string;
  customerId: string;
  customerName: string;
  title: string;
  description: string | null;
  status: "draft" | "published" | "archived";
  allowFullResDownload: boolean;
  coverAssetId: string | null;
  publishedByUserId: string | null;
  publishedAt: string | null;
  archivedAt: string | null;
  createdByUserId: string;
  createdAt: string;
  updatedAt: string;
  assetCount: number;
  activeGrantCount: number;
  assets: PhotoAssetDTO[];
  accessGrants: PhotoAlbumAccessGrantDTO[];
  recentEvents: PhotoDeliveryEventDTO[];
}

export interface PortalPhotoAssetDTO {
  id: string;
  displayFilename: string;
  detectedMimeType: string;
  width: number;
  height: number;
  byteSize: number;
  canDownload: boolean;
  isFavorite: boolean;
  thumbnailUrl: string;
  previewUrl: string;
  downloadUrl: string | null;
}

export interface PortalZipLimitsDTO {
  maxFiles: number;
  maxSourceBytes: number;
  maxArchiveBytes: number;
}

export interface PortalAlbumViewDTO {
  albumId: string;
  title: string;
  description: string | null;
  publishedAt: string | null;
  allowDownload: boolean;
  coverAssetId: string | null;
  favoriteCount: number;
  zipLimits: PortalZipLimitsDTO | null;
  branding: TenantBrandingDTO;
  assets: PortalPhotoAssetDTO[];
}

export type StudioResourceType =
  | "studio_room"
  | "photographer"
  | "makeup_artist"
  | "equipment"
  | "other";
export type StudioBookingStatus = "draft" | "confirmed" | "completed" | "cancelled";

export interface StudioResourceDTO {
  id: string;
  tenantId: string;
  locationId: string | null;
  roomId: string | null;
  staffUserId: string | null;
  resourceType: StudioResourceType;
  code: string;
  name: string;
  notes: string | null;
  isActive: boolean;
  createdAt: string;
  updatedAt: string;
}

export interface AffectedStudioBookingSummaryDTO {
  bookingId: string;
  bookingCode: string;
  sessionType: string;
  startsAt: string;
  endsAt: string;
}

export interface StudioUnavailabilityDTO {
  id: string;
  tenantId: string;
  resourceId: string;
  reasonType: "leave" | "maintenance" | "studio_closure" | "other";
  status: "active" | "cancelled";
  startsAt: string;
  endsAt: string;
  notes: string | null;
  createdByUserId: string;
  createdAt: string;
  affectedBookings: AffectedStudioBookingSummaryDTO[];
}

export interface StudioBookingAssignmentDTO {
  id: string;
  resourceId: string;
  resourceCode: string;
  resourceName: string;
  resourceType: string;
  roleLabel: string | null;
  startsAt: string;
  endsAt: string;
  status: "draft" | "active" | "released" | "completed";
}

export interface StudioBookingDTO {
  id: string;
  tenantId: string;
  customerId: string;
  customerName: string;
  bookingCode: string;
  sessionType: string;
  status: StudioBookingStatus;
  startsAt: string;
  endsAt: string;
  studioTimezone: string;
  notes: string | null;
  cancellationReason: string | null;
  version: number;
  createdByUserId: string;
  updatedByUserId: string;
  confirmedByUserId: string | null;
  confirmedAt: string | null;
  cancelledByUserId: string | null;
  cancelledAt: string | null;
  completedByUserId: string | null;
  completedAt: string | null;
  createdAt: string;
  updatedAt: string;
  assignments: StudioBookingAssignmentDTO[];
}

export interface StudioAvailabilitySlotDTO {
  kind: "confirmed_booking" | "unavailability";
  referenceId: string;
  label: string;
  startsAt: string;
  endsAt: string;
  conflictBookingIds: string[];
}

export interface StudioResourceAvailabilityDTO {
  resource: StudioResourceDTO;
  slots: StudioAvailabilitySlotDTO[];
  hasConflicts: boolean;
}

export interface StudioAvailabilityCalendarDTO {
  startsAt: string;
  endsAt: string;
  defaultTimezone: string;
  resources: StudioResourceAvailabilityDTO[];
}

export type ServicePackageStatus = "draft" | "active" | "archived";
export type ServicePackageCategory =
  | "wedding_studio"
  | "bridal_portrait"
  | "pre_wedding"
  | "family"
  | "editorial"
  | "lookbook"
  | "commercial"
  | "other";
export type ServicePackageItemType =
  | "resource_requirement"
  | "deliverable"
  | "makeup_service"
  | "costume_component"
  | "addon";

export interface ServicePackageItemInputDTO {
  itemType: ServicePackageItemType;
  resourceType?: StudioResourceType | null;
  rentalVariantId?: string | null;
  label: string;
  quantity?: number;
  isRequired?: boolean;
  notes?: string | null;
}

export interface ServicePackageItemDTO {
  id: string;
  itemType: ServicePackageItemType;
  resourceType: StudioResourceType | null;
  rentalVariantId: string | null;
  label: string;
  quantity: number;
  isRequired: boolean;
  notes: string | null;
}

export interface ServicePackageVersionDTO {
  id: string;
  tenantId: string;
  packageId: string;
  versionNumber: number;
  status: "draft" | "published" | "superseded" | "archived";
  nameSnapshot: string;
  categorySnapshot: ServicePackageCategory;
  description: string | null;
  customerDescription: string | null;
  plannedDurationMinutes: number;
  requiredSessionsCount: number;
  includedEditedPhotosCount: number;
  includedDeliveredPhotosCount: number;
  includesMakeup: boolean;
  includesCostumeRental: boolean;
  costumeAllowanceCount: number;
  referencePriceVnd: number;
  currency: string;
  notes: string | null;
  publishedByUserId: string | null;
  publishedAt: string | null;
  createdByUserId: string;
  createdAt: string;
  updatedAt: string;
  items: ServicePackageItemDTO[];
}

export interface ServicePackageDTO {
  id: string;
  tenantId: string;
  code: string;
  name: string;
  category: ServicePackageCategory;
  description: string | null;
  customerDescription: string | null;
  status: ServicePackageStatus;
  activeVersionId: string | null;
  version: number;
  createdByUserId: string;
  updatedByUserId: string;
  createdAt: string;
  updatedAt: string;
  versions: ServicePackageVersionDTO[];
}

export interface ServicePackagePreviewDTO {
  packageId: string;
  packageCode: string;
  versionId: string;
  versionNumber: number;
  versionStatus: "draft" | "published" | "superseded" | "archived";
  name: string;
  category: ServicePackageCategory;
  customerDescription: string | null;
  plannedDurationMinutes: number;
  requiredSessionsCount: number;
  includedEditedPhotosCount: number;
  includedDeliveredPhotosCount: number;
  includesMakeup: boolean;
  includesCostumeRental: boolean;
  costumeAllowanceCount: number;
  referencePriceVnd: number;
  currency: string;
  priceDisclaimer: string;
  costumeReservationNotice: string;
  requiredResourceTypes: string[];
  items: ServicePackageItemDTO[];
}

export type ServiceBookingStatus =
  | "draft"
  | "confirmed"
  | "in_production"
  | "completed"
  | "cancelled";

export interface LinkedRentalStatusDTO {
  rentalOrderId: string | null;
  rentalOrderCode: string | null;
  rentalOrderStatus: string | null;
  includesCostumeInPackage: boolean;
  costumeSecured: boolean;
  notice: string;
}

export interface ServiceBookingSessionDTO {
  id: string;
  sessionSequence: number;
  isCurrent: boolean;
  rescheduledFromSessionId: string | null;
  studioBooking: StudioBookingDTO;
}

export interface ServiceBookingDTO {
  id: string;
  tenantId: string;
  bookingCode: string;
  customerId: string;
  customerName: string;
  packageId: string;
  packageVersionId: string;
  packageSnapshot: {
    packageCode?: string;
    packageName?: string;
    versionNumber?: number;
    includedEditedPhotosCount?: number;
    includedDeliveredPhotosCount?: number;
    referencePriceVnd?: number;
    currency?: string;
    includesCostumeRental?: boolean;
  };
  status: ServiceBookingStatus;
  operationalCompletionStatus: "pending" | "completed";
  financialSettlementStatus: string;
  version: number;
  notes: string | null;
  cancellationReason: string | null;
  linkedRental: LinkedRentalStatusDTO | null;
  confirmedAt: string | null;
  cancelledAt: string | null;
  completedAt: string | null;
  createdAt: string;
  updatedAt: string;
  sessions: ServiceBookingSessionDTO[];
}

export type PhotoProductionStatus =
  | "not_started"
  | "in_progress"
  | "ready_for_review"
  | "ready_for_delivery"
  | "delivered";

export interface PhotoProductionTaskDTO {
  id: string;
  title: string;
  taskType: string;
  status: "todo" | "in_progress" | "done";
  assignedStaffUserId: string | null;
  completedAt: string | null;
  createdAt: string;
}

export interface PhotoProductionEventDTO {
  id: string;
  eventType: string;
  fromStatus: string | null;
  toStatus: string | null;
  actorUserId: string;
  notes: string | null;
  occurredAt: string;
}

export interface PhotoProductionJobDTO {
  id: string;
  tenantId: string;
  serviceBookingId: string;
  serviceBookingCode: string;
  serviceBookingStatus: string;
  operationalCompletionStatus: string;
  financialSettlementStatus: string;
  customerId: string;
  customerName: string;
  assignedStaffUserId: string | null;
  assignedStaffName: string | null;
  photoAlbumId: string | null;
  albumTitle: string | null;
  albumStatus: string | null;
  visibleAlbumAssetsCount: number;
  activeAccessGrantsCount: number;
  customerFavoritesCount: number;
  status: PhotoProductionStatus;
  requiredEditedPhotosCount: number;
  requiredDeliveredPhotosCount: number;
  editedPhotosCompletedCount: number;
  deliveryReady: boolean;
  deliveryBlockers: string[];
  version: number;
  notes: string | null;
  deliveryNotes: string | null;
  deliveredByUserId: string | null;
  deliveredAt: string | null;
  createdAt: string;
  updatedAt: string;
  tasks: PhotoProductionTaskDTO[];
  events: PhotoProductionEventDTO[];
}

export interface PortalDeliveryStatusDTO {
  albumId: string;
  hasProductionJob: boolean;
  productionStatus: PhotoProductionStatus | null;
  editedPhotosTarget: number;
  deliveredPhotosTarget: number;
  visiblePhotosCount: number;
  isDelivered: boolean;
  deliveredAt: string | null;
}

export type NotificationEventType =
  | "studio_booking_confirmed"
  | "studio_booking_rescheduled"
  | "studio_booking_cancelled"
  | "photo_production_ready_for_delivery"
  | "photo_album_access_link_issued"
  | "photo_album_access_expiring"
  | "photo_delivery_completed"
  | "rental_return_overdue";

export interface NotificationDeliveryDTO {
  id: string;
  outboxEventId: string;
  eventType: string;
  channel: string;
  subject: string;
  body: string;
  status: "sent" | "failed" | "dead_letter";
  providerName: string;
  providerMessageId: string | null;
  attemptNumber: number;
  sanitizedError: string | null;
  isRead: boolean;
  readAt: string | null;
  deliveredAt: string | null;
  createdAt: string;
}

export interface InAppNotificationFeedDTO {
  items: NotificationDeliveryDTO[];
  total: number;
  unreadCount: number;
}

export interface NotificationPreferenceDTO {
  eventType: NotificationEventType;
  inAppEnabled: boolean;
  emailEnabled: boolean;
  updatedAt: string | null;
}

export interface NotificationOutboxEventDTO {
  id: string;
  eventType: NotificationEventType;
  dedupeKey: string;
  sourceEntityType: string;
  sourceEntityId: string;
  recipientLabel: string | null;
  status: "pending" | "processing" | "processed" | "failed_retryable" | "dead_letter";
  attemptCount: number;
  maxAttempts: number;
  nextAttemptAt: string;
  lastError: string | null;
  createdAt: string;
  processedAt: string | null;
}

export interface ProcessOutboxResultDTO {
  claimed: number;
  processed: number;
  retried: number;
  deadLettered: number;
}

export interface AnalyticsWindowMetaDTO {
  startDate: string;
  endDate: string;
  timezone: string;
  windowStartUtc: string;
  windowEndUtc: string;
  workingHoursPerDay: number;
  utilizationFormula: string;
  financialDisclaimer: string;
}

export interface ResourceUtilizationRowDTO {
  resourceId: string;
  resourceCode: string;
  resourceName: string;
  resourceType: string;
  isActive: boolean;
  confirmedSessionCount: number;
  bookedMinutes: number;
  availableDenominatorMinutes: number;
  utilizationRate: number;
  activeUnavailabilityCount: number;
  affectedBookingConflictCount: number;
}

export interface SchedulingAnalyticsDTO {
  meta: AnalyticsWindowMetaDTO;
  studioSessionsByStatus: Record<string, number>;
  distinctServiceBookingsCount: number;
  distinctServiceBookingsByStatus: Record<string, number>;
  upcomingConfirmedNext7d: number;
  unavailabilityConflictCount: number;
  resources: ResourceUtilizationRowDTO[];
}

export interface StaffWorkloadRowDTO {
  staffUserId: string | null;
  staffName: string;
  activeJobsCount: number;
  deliveredJobsCount: number;
}

export interface ProductionAnalyticsDTO {
  meta: AnalyticsWindowMetaDTO;
  jobsByStatus: Record<string, number>;
  activeJobsCount: number;
  waitingForDeliveryCount: number;
  deliveredInWindowCount: number;
  averageTurnaroundHours: number | null;
  turnaroundSampleSize: number;
  albumsByStatus: Record<string, number>;
  activeAccessGrantsCount: number;
  portalDownloadsInWindow: number;
  customerFavoritesTotal: number;
  staffWorkload: StaffWorkloadRowDTO[];
}

export interface RentalHealthAnalyticsDTO {
  meta: AnalyticsWindowMetaDTO;
  assetsByCustodyStatus: Record<string, number>;
  assetsByLifecycleStatus: Record<string, number>;
  ordersByStatus: Record<string, number>;
  overdueReturnsCount: number;
  openBlockingIncidentsCount: number;
  affectedFutureReservationsCount: number;
  activeCleaningBlocksCount: number;
  activeMaintenanceBlocksCount: number;
}

export interface NotificationHealthAnalyticsDTO {
  meta: AnalyticsWindowMetaDTO;
  outboxByStatus: Record<string, number>;
  deliveriesByStatus: Record<string, number>;
  deliveriesByChannel: Record<string, number>;
  unreadInAppCount: number;
  deadLetterCount: number;
}

export interface AttentionItemDTO {
  category: string;
  severity: string;
  title: string;
  detail: string;
  targetTab: string;
  entityId: string;
}

export interface OperationsOverviewDTO {
  meta: AnalyticsWindowMetaDTO;
  scheduling: SchedulingAnalyticsDTO;
  production: ProductionAnalyticsDTO;
  rentalHealth: RentalHealthAnalyticsDTO;
  notificationHealth: NotificationHealthAnalyticsDTO;
  attentionItemsPreview: AttentionItemDTO[];
}

export const studioFlowClient = new StudioFlowClient();

// ---------------------------------------------------------------------------
// Batch C1: Public Studio Website DTOs & Unauthenticated Public Fetch Helpers
// ---------------------------------------------------------------------------

export interface PublicBrandingDTO {
  studioName: string;
  logoUrl: string | null;
  primaryColor: string;
  accentColor: string;
  surfaceColor: string;
  primaryForegroundColor: string;
  accentForegroundColor: string;
  surfaceForegroundColor: string;
}

export interface PublicContactDTO {
  phone: string | null;
  email: string | null;
  businessAddress: string | null;
  openingHours: string | null;
  socialLinks: Record<string, string>;
}

export interface PublicProfileContentDTO {
  displayName: string;
  tagline: string | null;
  description: string | null;
  aboutStory: string | null;
  contactPhone: string | null;
  contactEmail: string | null;
  businessAddress: string | null;
  openingHours: string | null;
  socialLinks: Record<string, string>;
  heroAssetId: string | null;
}

export interface UpdatePublicStudioProfilePayload {
  slug: string;
  displayName: string;
  tagline?: string | null;
  description?: string | null;
  aboutStory?: string | null;
  contactPhone?: string | null;
  contactEmail?: string | null;
  businessAddress?: string | null;
  openingHours?: string | null;
  socialLinks: Record<string, string | null>;
  heroAssetId?: string | null;
}

export interface OwnerPublicStudioProfileDTO {
  configured: boolean;
  slug: string;
  publishedSlug: string | null;
  publicUrlPath: string;
  status: "draft" | "published" | "unpublished";
  publicationVersion: number;
  hasUnpublishedChanges: boolean;
  draft: PublicProfileContentDTO;
  publishedSnapshot: PublicProfileContentDTO | null;
  branding: PublicBrandingDTO;
  publishedAt: string | null;
  updatedAt: string | null;
}

export interface OwnerPortfolioAssetDTO {
  id: string;
  title: string | null;
  caption: string | null;
  category: string | null;
  altText: string;
  mimeType: string;
  width: number;
  height: number;
  byteSize: number;
  isPublished: boolean;
  displayOrder: number;
  previewUrl: string;
  thumbnailUrl: string;
  createdAt: string;
  updatedAt: string;
}

export interface PublicPortfolioItemDTO {
  id: string;
  title: string | null;
  caption: string | null;
  category: string | null;
  altText: string;
  width: number;
  height: number;
  imageUrl: string;
  thumbnailUrl: string;
  displayOrder: number;
}

export interface PublicServiceDeliverablesDTO {
  editedPhotosCount: number;
  deliveredPhotosCount: number;
  includesMakeup: boolean;
  includesCostumeRental: boolean;
  costumeAllowanceCount: number;
  highlights: string[];
}

export interface PublicServicePackageDTO {
  slug: string;
  name: string;
  category: string;
  description: string | null;
  imageUrl: string | null;
  referencePriceVnd: number | null;
  currency: string | null;
  estimatedDurationMinutes: number;
  sessionsCount: number;
  deliverables: PublicServiceDeliverablesDTO;
}

export interface OwnerPublicServiceListingDTO {
  packageId: string;
  packageCode: string;
  packageName: string;
  packageStatus: string;
  category: string;
  hasPublishedVersion: boolean;
  canPublishToWebsite: boolean;
  publishedVersionNumber: number | null;
  referencePriceVnd: number | null;
  estimatedDurationMinutes: number | null;
  publicSlug: string;
  isPublished: boolean;
  showReferencePrice: boolean;
  publicTitle: string | null;
  publicDescription: string | null;
  coverAssetId: string | null;
  displayOrder: number;
}

export interface PublicStudioSiteDTO {
  slug: string;
  isPreview: boolean;
  displayName: string;
  tagline: string | null;
  description: string | null;
  aboutStory: string | null;
  contact: PublicContactDTO;
  branding: PublicBrandingDTO;
  heroImageUrl: string | null;
  publicationVersion: number;
  publishedAt: string | null;
  portfolio: PublicPortfolioItemDTO[];
  services: PublicServicePackageDTO[];
  hasPublicCostumes?: boolean;
  publicCostumeCount?: number;
}

export function resolvePublicApiUrl(relativePath: string): string {
  if (!relativePath || relativePath.startsWith("http") || relativePath.startsWith("blob:")) {
    return relativePath;
  }
  return `${studioFlowClient.getApiBaseUrl()}${relativePath}`;
}

/**
 * Strictly unauthenticated public fetch — NEVER sends staff cookies, Authorization, or X-Tenant-Id.
 */
export async function fetchPublicStudioSite(
  slug: string,
  signal?: AbortSignal,
): Promise<PublicStudioSiteDTO | null> {
  const res = await fetch(
    `${studioFlowClient.getApiBaseUrl()}/api/v1/public/studios/${encodeURIComponent(slug)}`,
    {
      method: "GET",
      credentials: "omit",
      cache: "no-cache",
      headers: { Accept: "application/json" },
      signal,
    },
  );
  if (res.status === 404) {
    return null;
  }
  if (!res.ok) {
    throw new Error(`Không thể tải trang studio (${res.status})`);
  }
  return (await res.json()) as PublicStudioSiteDTO;
}

// ---------------------------------------------------------------------------
// Batch C2: Public Booking Inquiries DTOs & Anonymous Submission Helper
// ---------------------------------------------------------------------------

export interface CreatePublicBookingInquiryPayload {
  serviceSlug?: string | null;
  customerName: string;
  customerPhone: string;
  customerEmail?: string | null;
  preferredDate: string; // YYYY-MM-DD
  preferredTimeSlot?: string | null;
  customerMessage?: string | null;
  privacyConsentAccepted: boolean;
  website?: string;
}

export interface PublicBookingInquiryReceiptDTO {
  inquiryCode: string;
  status: string;
  studioDisplayName: string;
  serviceName: string | null;
  preferredDate: string;
  preferredTimeSlot: string | null;
  createdAt: string;
  disclaimer: string;
}

export interface MatchingCustomerCandidateDTO {
  id: string;
  fullName: string;
  phone: string;
  email: string | null;
}

export type BookingInquiryStatusType =
  | "new"
  | "contacting"
  | "converted"
  | "rejected"
  | "cancelled";

export interface StaffBookingInquiryDTO {
  id: string;
  inquiryCode: string;
  status: BookingInquiryStatusType;
  requestSource: string;
  publicServiceListingId: string | null;
  packageId: string | null;
  packageVersionId: string | null;
  serviceNameSnapshot: string | null;
  customerName: string;
  customerPhone: string;
  customerEmail: string | null;
  preferredDate: string;
  preferredTimeSlot: string | null;
  customerMessage: string | null;
  assignedStaffUserId: string | null;
  assignedStaffName: string | null;
  consultationNotes: string | null;
  rejectionReason: string | null;
  linkedCustomerId: string | null;
  linkedServiceBookingId: string | null;
  linkedBookingCode: string | null;
  version: number;
  createdAt: string;
  updatedAt: string;
  matchingCustomers: MatchingCustomerCandidateDTO[];
}

export interface StaffBookingInquiryListDTO {
  items: StaffBookingInquiryDTO[];
  total: number;
  limit: number;
  offset: number;
  countsByStatus: Record<string, number>;
}

export interface ConvertInquiryToDraftBookingDTO {
  inquiry: StaffBookingInquiryDTO;
  serviceBookingId: string;
  bookingCode: string;
  bookingStatus: string;
  customerId: string;
  createdNewCustomer: boolean;
}

export class PublicInquirySubmitError extends Error {
  readonly status: number;
  readonly code: string;
  constructor(message: string, status: number, code: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

/**
 * Strictly unauthenticated public inquiry submission (credentials: "omit").
 */
export async function submitPublicBookingInquiry(
  slug: string,
  payload: CreatePublicBookingInquiryPayload,
  idempotencyKey: string,
): Promise<PublicBookingInquiryReceiptDTO> {
  const res = await fetch(
    `${studioFlowClient.getApiBaseUrl()}/api/v1/public/studios/${encodeURIComponent(slug)}/booking-requests`,
    {
      method: "POST",
      credentials: "omit",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
        "Idempotency-Key": idempotencyKey,
      },
      body: JSON.stringify(payload),
    },
  );
  if (!res.ok) {
    let code = "INQUIRY_SUBMIT_FAILED";
    let message = `Không thể gửi yêu cầu (${res.status})`;
    try {
      const body = (await res.json()) as ApiErrorBody;
      if (body.error?.code) code = body.error.code;
      if (body.error?.message) message = body.error.message;
    } catch {
      // Ignore non-JSON body
    }
    throw new PublicInquirySubmitError(message, res.status, code);
  }
  return (await res.json()) as PublicBookingInquiryReceiptDTO;
}

// Batch C3: Customer Journey Portal Staff Access DTOs
export interface JourneyAccessGrantDTO {
  id: string;
  serviceBookingId: string;
  label: string | null;
  status: "active" | "expired" | "revoked";
  expiresAt: string;
  revokedAt: string | null;
  replacedByGrantId: string | null;
  authorizedAlbumGrantId?: string | null;
  albumAccessAuthorized?: boolean;
  createdAt: string;
  lastAccessedAt: string | null;
}

export interface CreatedJourneyAccessGrantDTO {
  grant: JourneyAccessGrantDTO;
  accessToken: string;
  portalPath: string;
}

export interface BookingJourneyAccessOverviewDTO {
  serviceBookingId: string;
  bookingCode: string;
  customerPreparationNotes: string | null;
  linkedAlbumReadyToAuthorize?: boolean;
  linkedAlbumTitle?: string | null;
  grants: JourneyAccessGrantDTO[];
}

// Batch C3: Customer-Facing Journey Portal DTOs & Cookie-Scoped Helpers
export type JourneyStageCode =
  | "inquiry_received"
  | "draft_booking"
  | "confirmed_booking"
  | "scheduled_session"
  | "completed_session"
  | "production_in_progress"
  | "customer_review_available"
  | "album_ready"
  | "delivered"
  | "cancelled";

export type AlbumAvailabilityState =
  | "unavailable"
  | "preparing"
  | "access_revoked"
  | "ready"
  | "delivered";

export interface JourneyStudioContactDTO {
  displayName: string;
  tagline: string | null;
  publicSlug: string | null;
  heroImageUrl: string | null;
  phone: string | null;
  email: string | null;
  businessAddress: string | null;
  openingHours: string | null;
  socialLinks: Record<string, string>;
}

export interface JourneyCustomerGreetingDTO {
  greetingName: string;
}

export interface JourneyPackageSnapshotDTO {
  packageName: string;
  category: string | null;
  customerDescription: string | null;
  plannedDurationMinutes: number | null;
  requiredSessionsCount: number;
  includedEditedPhotosCount: number;
  includedDeliveredPhotosCount: number;
  includesMakeup: boolean;
  includesCostumeRental: boolean;
  costumeAllowanceCount: number;
  highlights: string[];
}

export interface JourneySessionDTO {
  sessionSequence: number;
  startsAt: string;
  endsAt: string;
  timezone: string;
  status: "draft" | "confirmed" | "completed" | "cancelled";
  locationName: string | null;
  locationAddress: string | null;
  wasRescheduled: boolean;
  rescheduledAt: string | null;
}

export interface JourneyProductionDTO {
  hasJob: boolean;
  status:
    | "not_started"
    | "in_progress"
    | "ready_for_review"
    | "ready_for_delivery"
    | "delivered"
    | null;
  updatedAt: string | null;
  deliveredAt: string | null;
}

export interface JourneyMilestoneDTO {
  key: JourneyStageCode;
  state: "completed" | "current" | "upcoming" | "cancelled";
  occurredAt: string | null;
}

export interface JourneyAlbumSummaryDTO {
  albumId: string;
  title: string;
  description: string | null;
  publishedAt: string | null;
  photoCount: number;
  favoriteCount: number;
  allowDownload: boolean;
  accessState: "ready" | "delivered";
  coverThumbnailUrl: string | null;
}

export interface JourneyBookingDTO {
  bookingCode: string;
  status: "draft" | "confirmed" | "in_production" | "completed" | "cancelled";
  createdAt: string;
  confirmedAt: string | null;
  cancelledAt: string | null;
  completedAt: string | null;
  hasInquiryOrigin: boolean;
  inquiryCode: string | null;
  inquiryCreatedAt: string | null;
  preparationInstructions: string | null;
}

export interface CustomerJourneyOverviewDTO {
  journeyId: string;
  expiresAt: string;
  branding: TenantBrandingDTO;
  studio: JourneyStudioContactDTO;
  customer: JourneyCustomerGreetingDTO;
  booking: JourneyBookingDTO;
  packageSummary: JourneyPackageSnapshotDTO;
  sessions: JourneySessionDTO[];
  production: JourneyProductionDTO;
  journeyStage: JourneyStageCode;
  timeline: JourneyMilestoneDTO[];
  albumAvailability: AlbumAvailabilityState;
  albums: JourneyAlbumSummaryDTO[];
}

export interface JourneyAlbumOpenSessionDTO {
  albumId: string;
  expiresIn: number;
  allowDownload: boolean;
}

export class JourneyPortalError extends Error {
  readonly status: number;
  readonly code: string;

  constructor(message: string, status: number, code: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

async function _parseJourneyError(res: Response, fallbackMsg: string): Promise<JourneyPortalError> {
  let code = "JOURNEY_ACCESS_DENIED";
  let message = fallbackMsg;
  try {
    const body = (await res.json()) as ApiErrorBody;
    if (body.error?.code) code = body.error.code;
    if (body.error?.message) message = body.error.message;
  } catch {
    // Ignore non-JSON body
  }
  return new JourneyPortalError(message, res.status, code);
}

/**
 * Exchange opaque journey grant token for HttpOnly customer journey session cookie.
 * Never attaches staff Authorization headers.
 */
export async function exchangeCustomerJourneyToken(
  journeyId: string,
  accessToken: string,
): Promise<{ journeyId: string; expiresIn: number }> {
  const res = await fetch(
    `${studioFlowClient.getApiBaseUrl()}/api/v1/portal/journey/${encodeURIComponent(journeyId)}/exchange`,
    {
      method: "POST",
      credentials: "include",
      referrerPolicy: "no-referrer",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
      },
      body: JSON.stringify({ accessToken }),
    },
  );
  if (!res.ok) {
    throw await _parseJourneyError(
      res,
      "Liên kết truy cập hành trình không hợp lệ, đã hết hạn hoặc đã bị thu hồi.",
    );
  }
  return (await res.json()) as { journeyId: string; expiresIn: number };
}

/**
 * Load strict allowlisted customer journey overview using HttpOnly journey cookie.
 */
export async function fetchCustomerJourneyOverview(
  journeyId: string,
): Promise<CustomerJourneyOverviewDTO> {
  const res = await fetch(
    `${studioFlowClient.getApiBaseUrl()}/api/v1/portal/journey/${encodeURIComponent(journeyId)}`,
    {
      method: "GET",
      credentials: "include",
      referrerPolicy: "no-referrer",
      headers: { Accept: "application/json" },
    },
  );
  if (!res.ok) {
    throw await _parseJourneyError(
      res,
      "Phiên xem hành trình đã hết hạn hoặc quyền truy cập đã được thu hồi.",
    );
  }
  return (await res.json()) as CustomerJourneyOverviewDTO;
}

/**
 * Bridge an authorized journey session into an explicitly linked & authorized photo album.
 */
export async function openCustomerJourneyAlbumSession(
  journeyId: string,
  albumId: string,
): Promise<JourneyAlbumOpenSessionDTO> {
  const res = await fetch(
    `${studioFlowClient.getApiBaseUrl()}/api/v1/portal/journey/${encodeURIComponent(journeyId)}/albums/${encodeURIComponent(albumId)}/open-session`,
    {
      method: "POST",
      credentials: "include",
      referrerPolicy: "no-referrer",
      headers: { Accept: "application/json" },
    },
  );
  if (!res.ok) {
    throw await _parseJourneyError(
      res,
      "Bộ ảnh này chưa được mở chia sẻ hoặc quyền truy cập album đã bị thu hồi.",
    );
  }
  return (await res.json()) as JourneyAlbumOpenSessionDTO;
}

// ============================================================================
// Batch C4: Public DressRent Costume Catalog & Rental Inquiry DTOs / Helpers
// ============================================================================

export type ReferencePriceUnit = "per_day" | "per_session" | "per_event";

export interface OwnerCostumeSizeOptionDTO {
  variantId: string;
  sizeLabel: string;
  color: string;
}

export interface OwnerPublicCostumeListingDTO {
  productId: string;
  productSku: string;
  productName: string;
  productIsActive: boolean;
  categoryName: string | null;
  categorySlug: string | null;
  availableSizes: OwnerCostumeSizeOptionDTO[];
  listingId: string | null;
  publicSlug: string | null;
  isPublished: boolean;
  showReferencePrice: boolean;
  referencePriceVnd: number | null;
  referencePriceUnit: ReferencePriceUnit;
  publicTitle: string | null;
  publicDescription: string | null;
  coverAssetId: string | null;
  galleryAssetIds: string[];
  displayOrder: number;
  updatedAt: string | null;
}

export interface UpsertPublicCostumeListingPayload {
  publicSlug: string;
  isPublished: boolean;
  showReferencePrice: boolean;
  referencePriceVnd?: number | null;
  referencePriceUnit?: ReferencePriceUnit;
  publicTitle?: string | null;
  publicDescription?: string | null;
  coverAssetId?: string | null;
  galleryAssetIds?: string[];
  displayOrder?: number;
}

export interface PublicCostumeSizeOptionDTO {
  sizeLabel: string;
  color: string;
}

export interface PublicCostumeCategoryDTO {
  slug: string;
  name: string;
  itemCount: number;
}

export interface PublicCostumeListingDTO {
  publicSlug: string;
  title: string;
  categoryName: string | null;
  categorySlug: string | null;
  description: string | null;
  availableSizes: PublicCostumeSizeOptionDTO[];
  referencePriceVnd: number | null;
  referencePriceUnit: ReferencePriceUnit;
  showReferencePrice: boolean;
  coverImageUrl: string | null;
  galleryImageUrls: string[];
  displayOrder: number;
}

export interface PublicCostumeCatalogDTO {
  studioSlug: string;
  studioDisplayName: string;
  items: PublicCostumeListingDTO[];
  total: number;
  limit: number;
  offset: number;
  categories: PublicCostumeCategoryDTO[];
}

export interface PublicRentalInquiryItemPayload {
  costumeSlug: string;
  preferredSizeLabel?: string | null;
  preferredColor?: string | null;
  quantity?: number;
}

export interface CreatePublicRentalInquiryPayload {
  items: PublicRentalInquiryItemPayload[];
  requestedStartDate: string;
  requestedEndDate: string;
  customerName: string;
  customerPhone: string;
  customerEmail?: string | null;
  customerNotes?: string | null;
  privacyConsentAccepted: boolean;
  website?: string;
}

export interface PublicRentalInquiryReceiptItemDTO {
  costumeSlug: string;
  productName: string;
  preferredSizeLabel: string | null;
  preferredColor: string | null;
  quantity: number;
}

export interface PublicRentalInquiryReceiptDTO {
  inquiryCode: string;
  status: string;
  studioDisplayName: string;
  items: PublicRentalInquiryReceiptItemDTO[];
  requestedStartDate: string;
  requestedEndDate: string;
  createdAt: string;
  disclaimer: string;
}

export interface StaffRentalInquiryItemDTO {
  id: string;
  productId: string;
  publicSlugSnapshot: string;
  productNameSnapshot: string;
  preferredSizeLabel: string | null;
  preferredColor: string | null;
  quantity: number;
}

export interface CandidatePhysicalAssetDTO {
  assetId: string;
  productId: string;
  assetCode: string;
  sizeLabel: string | null;
  color: string | null;
  conditionGrade: string;
  lifecycleStatus: string;
  custodyStatus: string;
  isAvailableForWindow: boolean;
  unavailableReason: string | null;
}

export interface StaffRentalInquiryDTO {
  id: string;
  inquiryCode: string;
  customerName: string;
  customerPhone: string;
  customerEmail: string | null;
  requestedStartDate: string;
  requestedEndDate: string;
  customerNotes: string | null;
  status: "new" | "contacting" | "converted" | "rejected" | "cancelled";
  assignedStaffUserId: string | null;
  assignedStaffName: string | null;
  consultationNotes: string | null;
  rejectionReason: string | null;
  linkedCustomerId: string | null;
  linkedRentalOrderId: string | null;
  linkedRentalOrderCode: string | null;
  version: number;
  createdAt: string;
  updatedAt: string;
  items: StaffRentalInquiryItemDTO[];
  matchingCustomers: MatchingCustomerCandidateDTO[];
  candidateAssets: CandidatePhysicalAssetDTO[];
}

export interface StaffRentalInquiryListDTO {
  items: StaffRentalInquiryDTO[];
  total: number;
  limit: number;
  offset: number;
  countsByStatus: Record<string, number>;
}

export interface ConvertRentalInquiryToDraftOrderDTO {
  inquiry: StaffRentalInquiryDTO;
  rentalOrderId: string;
  orderCode: string;
  orderStatus: string;
  customerId: string;
  createdNewCustomer: boolean;
  draftItemCount: number;
}

/**
 * Strictly unauthenticated public costume catalog fetch (credentials: "omit").
 */
export async function fetchPublicCostumeCatalog(
  slug: string,
  options?: { search?: string; category?: string; limit?: number; offset?: number },
  signal?: AbortSignal,
): Promise<PublicCostumeCatalogDTO> {
  const params = new URLSearchParams();
  if (options?.search && options.search.trim()) params.set("search", options.search.trim());
  if (options?.category && options.category !== "all") params.set("category", options.category);
  params.set("limit", String(options?.limit ?? 12));
  params.set("offset", String(options?.offset ?? 0));
  const res = await fetch(
    `${studioFlowClient.getApiBaseUrl()}/api/v1/public/studios/${encodeURIComponent(slug)}/costumes?${params.toString()}`,
    {
      method: "GET",
      credentials: "omit",
      headers: { Accept: "application/json" },
      signal,
    },
  );
  if (!res.ok) {
    throw new Error(`Không thể tải danh mục trang phục (${res.status})`);
  }
  return (await res.json()) as PublicCostumeCatalogDTO;
}

export async function fetchPublicCostumeDetail(
  slug: string,
  costumeSlug: string,
  signal?: AbortSignal,
): Promise<PublicCostumeListingDTO> {
  const res = await fetch(
    `${studioFlowClient.getApiBaseUrl()}/api/v1/public/studios/${encodeURIComponent(slug)}/costumes/${encodeURIComponent(costumeSlug)}`,
    {
      method: "GET",
      credentials: "omit",
      headers: { Accept: "application/json" },
      signal,
    },
  );
  if (!res.ok) {
    throw new Error(`Không tìm thấy thông tin trang phục (${res.status})`);
  }
  return (await res.json()) as PublicCostumeListingDTO;
}

export async function submitPublicRentalInquiry(
  slug: string,
  payload: CreatePublicRentalInquiryPayload,
  idempotencyKey: string,
): Promise<PublicRentalInquiryReceiptDTO> {
  const res = await fetch(
    `${studioFlowClient.getApiBaseUrl()}/api/v1/public/studios/${encodeURIComponent(slug)}/rental-inquiries`,
    {
      method: "POST",
      credentials: "omit",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
        "Idempotency-Key": idempotencyKey,
      },
      body: JSON.stringify(payload),
    },
  );
  if (!res.ok) {
    let code = "RENTAL_INQUIRY_SUBMIT_FAILED";
    let message = `Không thể gửi yêu cầu thuê trang phục (${res.status})`;
    try {
      const body = (await res.json()) as ApiErrorBody;
      if (body.error?.code) code = body.error.code;
      if (body.error?.message) message = body.error.message;
    } catch {
      // Ignore non-JSON body
    }
    throw new PublicInquirySubmitError(message, res.status, code);
  }
  return (await res.json()) as PublicRentalInquiryReceiptDTO;
}
