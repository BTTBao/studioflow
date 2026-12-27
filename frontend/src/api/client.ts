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
  version: number;
  items: RentalOrderItemDTO[];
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

export class StudioFlowApiError extends Error {
  readonly status: number;
  readonly code: string;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

export class StudioFlowClient {
  private baseUrl: string;
  private accessToken: string | null = null;
  private tenantIdHeader: string | null = null;

  constructor(baseUrl = import.meta.env.VITE_API_BASE_URL ?? "http://127.0.0.1:8000") {
    this.baseUrl = baseUrl.replace(/\/$/, "");
  }

  setSession(accessToken: string | null, tenantIdHeader: string | null = null): void {
    this.accessToken = accessToken;
    this.tenantIdHeader = tenantIdHeader;
  }

  async request<T>(path: string, init: RequestInit = {}): Promise<T> {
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

    const res = await fetch(`${this.baseUrl}${path}`, { ...init, headers });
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

  login(email: string, password: string): Promise<{ accessToken: string; refreshToken: string }> {
    return this.request("/api/v1/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    });
  }

  logout(refreshToken: string): Promise<void> {
    return this.request("/api/v1/auth/logout", {
      method: "POST",
      body: JSON.stringify({ refreshToken }),
    });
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

  listCustomers(limit = 50, offset = 0): Promise<PaginatedResponse<CustomerItem>> {
    return this.request(`/api/v1/customers?limit=${limit}&offset=${offset}`);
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
}
