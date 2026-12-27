import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  useState,
  type ReactNode,
} from "react";

export type Locale = "vi" | "en";

const LOCALE_STORAGE_KEY = "sf_locale";

function readInitialLocale(): Locale {
  try {
    const saved = window.localStorage.getItem(LOCALE_STORAGE_KEY);
    if (saved === "vi" || saved === "en") return saved;
  } catch {
    // Ignore storage access errors
  }
  return "vi";
}

const DICT = {
  vi: {
    appSubtitle: "Nền tảng vận hành Studio",
    portalSubtitle: "Cổng nhận ảnh riêng tư cho khách hàng",
    signInTitle: "Đăng nhập nhân sự Studio",
    email: "Email",
    password: "Mật khẩu",
    tenantIdOptional: "Mã Studio (tùy chọn cho tài khoản nhiều studio)",
    tenantIdPlaceholder: "Tự động nhận diện cho tài khoản một studio",
    signInBtn: "Đăng nhập",
    signOutBtn: "Đăng xuất",
    restoringSession: "Đang khôi phục phiên đăng nhập...",
    openMenu: "Mở menu điều hướng",
    closeMenu: "Đóng menu",
    collapseSidebar: "Thu gọn thanh bên",
    expandSidebar: "Mở rộng thanh bên",
    notificationsShortcut: "Thông báo",
    // Sidebar section headings
    secOperations: "Vận hành",
    secStudioPhoto: "Studio & Ảnh",
    secDressRent: "Trang phục",
    secAdmin: "Quản trị",
    // Primary hubs (3–5 per role)
    hubToday: "Hôm nay",
    hubMyWork: "Công việc của tôi",
    hubCashier: "Thu ngân & Tài chính",
    hubBookings: "Lịch & Đặt dịch vụ",
    hubPhotos: "Ảnh & Giao khách",
    hubDressRent: "Trang phục DressRent",
    hubAdmin: "Quản trị",
    // Contextual sub-tabs
    tabAnalytics: "Tổng quan vận hành",
    tabMyWork: "Việc hôm nay",
    tabNotifications: "Thông báo",
    tabServiceBookings: "Đặt gói chụp",
    tabStudio: "Lịch phòng & nhân sự",
    tabPackages: "Gói dịch vụ",
    tabProduction: "Xử lý ảnh",
    tabPhotos: "Album & Giao khách",
    tabCalendar: "Lịch trống trang phục",
    tabCustody: "Bàn giao & Sự cố",
    tabOrders: "Đơn thuê nháp",
    tabCatalog: "Kho & Khách hàng",
    tabFinance: "Sổ tài chính",
    tabStaff: "Nhân sự & Lời mời",
    tabBranding: "Thương hiệu Studio",
    tabPolicy: "Chính sách thuê",
    tabSessions: "Phiên đăng nhập",
    // Operations Dashboard
    dashTitle: "Tổng quan vận hành Studio",
    dashSubtitle:
      "Báo cáo vận hành cho Chủ studio & Quản lý: Lịch chụp, Xử lý ảnh, Trang phục DressRent và Thông báo.",
    dashDisclaimer:
      "Chỉ số vận hành nội bộ. StudioFlow chưa ghi nhận doanh thu hoặc lợi nhuận đã đối soát từ phiếu thu thủ công hoặc giá tham khảo.",
    dashQuickActions: "Thao tác nhanh hôm nay",
    qaNewBooking: "Đặt gói chụp mới",
    qaProduction: "Mở bảng xử lý ảnh",
    qaPhotoDelivery: "Giao ảnh khách hàng",
    qaCustody: "Kiểm tra sự cố & trả trễ",
    startDate: "Từ ngày",
    endDate: "Đến ngày",
    resourceType: "Loại tài nguyên",
    allResourceTypes: "Tất cả tài nguyên",
    applyFilters: "Áp dụng bộ lọc",
    loadingMetrics: "Đang tải dữ liệu vận hành...",
    kpiUpcoming7d: "Lịch chụp sắp tới (7 ngày)",
    kpiDistinctServiceBookings: "Đặt gói dịch vụ",
    kpiActiveProd: "Đơn xử lý ảnh đang chạy",
    kpiReadyForDelivery: "Sẵn sàng giao ảnh",
    kpiAvgTurnaround: "Thời gian xử lý TB",
    kpiOverdueReturns: "Trang phục trả trễ",
    kpiOpenIncidents: "Sự cố đang mở",
    kpiNotifHealth: "Thông báo vận hành",
    kpiUnread: "chưa đọc",
    kpiDeadLetter: "Lỗi gửi (Dead-letter)",
    resourceUtilization: "Hiệu suất sử dụng tài nguyên",
    prodWorkloadTitle: "Khối lượng xử lý ảnh & Giao khách",
    attentionItemsTitle: "Mục cần xử lý ngay",
    noUrgentAlerts: "Hiện chưa có cảnh báo vận hành khẩn cấp.",
    inspectBtn: "Kiểm tra",
    // Notifications
    notifTitle: "Trung tâm Thông báo",
    notifSubtitle:
      "Thông báo vận hành qua bảng hàng đợi PostgreSQL (outbox). Gửi email/SMS/Zalo thật ra ngoài đang được tắt trong giai đoạn thí điểm.",
    unreadCountLabel: "Chưa đọc",
    unreadOnly: "Chỉ hiện chưa đọc",
    refresh: "Làm mới",
    processOutboxNow: "Xử lý hàng đợi ngay",
    scanReminders: "Quét nhắc lịch quá hạn",
    inAppFeedTitle: "Danh sách thông báo nội bộ",
    noNotifsYet: "Chưa có thông báo nào.",
    markRead: "Đánh dấu đã đọc",
    notifPrefsTitle: "Cài đặt kênh thông báo (Chủ studio / Quản lý)",
    notifOutboxTitle: "Hàng đợi Outbox & Lịch sử gửi",
    // Customer Portal
    portalLoading: "Đang tải bộ sưu tập ảnh riêng tư của bạn...",
    portalUnavailableTitle: "Không thể truy cập Album ảnh",
    portalContactStudio: "Vui lòng liên hệ studio nếu bạn cần cấp lại đường dẫn nhận ảnh mới.",
    portalDeliveryStatus: "Trạng thái giao ảnh",
    portalDeliverableReady: "ảnh đã sẵn sàng",
    portalPhotosCount: "ảnh",
    portalFavoritesCount: "ảnh yêu thích",
    portalDownloadsEnabled: "Cho phép tải ảnh chất lượng gốc",
    portalPreviewOnly: "Chỉ xem trước (không cho tải gốc)",
    portalShowFavoritesOnly: "Chỉ hiện ảnh yêu thích",
    portalDownloadFavoritesZip: "Tải ZIP ảnh yêu thích",
    portalDownloadAllZip: "Tải tất cả (ZIP)",
    portalFavorite: "Yêu thích",
    portalFavorited: "Đã thích",
    portalPreview: "Xem lớn",
    portalDownload: "Tải gốc",
    portalClose: "Đóng",
    // Staff My Work
    myWorkTitle: "Công việc hôm nay của tôi",
    myWorkSubtitle: "Tổng hợp đơn xử lý ảnh đang mở và thông báo vận hành mới nhất.",
    myWorkOpenJobs: "Đơn xử lý ảnh đang thực hiện",
    myWorkNoJobs: "Chưa có đơn xử lý ảnh nào đang mở.",
    myWorkUnreadNotifs: "Thông báo chưa đọc",
    myWorkNoUnread: "Bạn đã đọc hết tất cả thông báo.",
    openWorkflow: "Mở xử lý",
    // Catalog
    physicalAssets: "Trang phục vật lý",
    assetCode: "Mã trang phục",
    size: "Kích cỡ",
    condition: "Tình trạng",
    lifecycle: "Trạng thái vòng đời",
    custody: "Vị trí nắm giữ",
    catalogProducts: "Sản phẩm & Biến thể",
    customers: "Khách hàng",
  },
  en: {
    appSubtitle: "Studio Operations Platform",
    portalSubtitle: "Private Customer Photo Delivery",
    signInTitle: "Studio Staff Sign In",
    email: "Email",
    password: "Password",
    tenantIdOptional: "Tenant ID (optional, for multi-tenant accounts)",
    tenantIdPlaceholder: "Auto-detected for single-studio users",
    signInBtn: "Sign In",
    signOutBtn: "Sign out",
    restoringSession: "Restoring session...",
    openMenu: "Open navigation menu",
    closeMenu: "Close menu",
    collapseSidebar: "Collapse sidebar",
    expandSidebar: "Expand sidebar",
    notificationsShortcut: "Notifications",
    secOperations: "Operations",
    secStudioPhoto: "Studio & Photo",
    secDressRent: "DressRent",
    secAdmin: "Administration",
    hubToday: "Today",
    hubMyWork: "My Work",
    hubCashier: "Cashier & Finance",
    hubBookings: "Bookings & Schedule",
    hubPhotos: "Photo & Delivery",
    hubDressRent: "DressRent",
    hubAdmin: "Administration",
    tabAnalytics: "Operations Dashboard",
    tabMyWork: "My Work",
    tabNotifications: "Notifications",
    tabServiceBookings: "Service Bookings",
    tabStudio: "Studio Scheduling",
    tabPackages: "Service Packages",
    tabProduction: "Photo Production",
    tabPhotos: "Photo Delivery",
    tabCalendar: "Availability Calendar",
    tabCustody: "Custody & Incidents",
    tabOrders: "Draft Orders",
    tabCatalog: "Catalog & Assets",
    tabFinance: "Finance & Settlement",
    tabStaff: "Staff & Invites",
    tabBranding: "Branding Settings",
    tabPolicy: "Rental Policy",
    tabSessions: "Sessions",
    dashTitle: "Studio Operations Dashboard",
    dashSubtitle:
      "Owner & Manager operational reporting across Studio Scheduling, Photo Production, DressRent Custody, and Notifications.",
    dashDisclaimer:
      "Operational metrics only. StudioFlow does not report verified revenue or profit from unverified manual financial recordings or package reference prices.",
    dashQuickActions: "Quick Actions",
    qaNewBooking: "New Service Booking",
    qaProduction: "Open Photo Production",
    qaPhotoDelivery: "Deliver Photos",
    qaCustody: "Inspect Overdue & Incidents",
    startDate: "Start Date",
    endDate: "End Date",
    resourceType: "Resource Type",
    allResourceTypes: "All Resource Types",
    applyFilters: "Apply Filters",
    loadingMetrics: "Loading operations metrics...",
    kpiUpcoming7d: "Upcoming Sessions (7d)",
    kpiDistinctServiceBookings: "Distinct Service Bookings",
    kpiActiveProd: "Active Production Jobs",
    kpiReadyForDelivery: "Ready for Delivery",
    kpiAvgTurnaround: "Avg Turnaround",
    kpiOverdueReturns: "Overdue Rental Returns",
    kpiOpenIncidents: "Open Blocking Incidents",
    kpiNotifHealth: "Notification Health",
    kpiUnread: "Unread",
    kpiDeadLetter: "Dead-letter",
    resourceUtilization: "Resource Utilization",
    prodWorkloadTitle: "Photo Production Workload & Delivery",
    attentionItemsTitle: "Actionable Attention Items",
    noUrgentAlerts: "No urgent operational alerts right now.",
    inspectBtn: "Inspect",
    notifTitle: "Notification Center",
    notifSubtitle:
      "Operational notifications backed by a transactional PostgreSQL outbox. Real external email/SMS/Zalo sending is disabled in this pilot phase.",
    unreadCountLabel: "Unread",
    unreadOnly: "Unread only",
    refresh: "Refresh",
    processOutboxNow: "Process Outbox Now",
    scanReminders: "Scan Operational Reminders",
    inAppFeedTitle: "In-App Operational Feed",
    noNotifsYet: "No in-app notifications yet.",
    markRead: "Mark Read",
    notifPrefsTitle: "Tenant Notification Preferences (Owner / Manager)",
    notifOutboxTitle: "Outbox Queue & Delivery History",
    portalLoading: "Loading your private studio gallery...",
    portalUnavailableTitle: "Album Access Unavailable",
    portalContactStudio: "Please contact your studio if you need a fresh photo delivery link.",
    portalDeliveryStatus: "Delivery Status",
    portalDeliverableReady: "deliverable photos ready",
    portalPhotosCount: "photo(s)",
    portalFavoritesCount: "favorite(s)",
    portalDownloadsEnabled: "Full-resolution downloads enabled",
    portalPreviewOnly: "Preview only (downloads disabled)",
    portalShowFavoritesOnly: "Show favorites only",
    portalDownloadFavoritesZip: "Download Favorites ZIP",
    portalDownloadAllZip: "Download All ZIP",
    portalFavorite: "Favorite",
    portalFavorited: "Favorited",
    portalPreview: "Preview",
    portalDownload: "Download",
    portalClose: "Close",
    myWorkTitle: "My Work Today",
    myWorkSubtitle: "Your active photo production jobs and latest operational notifications.",
    myWorkOpenJobs: "Open Photo Production Jobs",
    myWorkNoJobs: "No open photo production jobs right now.",
    myWorkUnreadNotifs: "Unread Notifications",
    myWorkNoUnread: "All notifications have been read.",
    openWorkflow: "Open",
    physicalAssets: "Physical Assets",
    assetCode: "Asset Code",
    size: "Size",
    condition: "Condition",
    lifecycle: "Lifecycle",
    custody: "Custody",
    catalogProducts: "Catalog Products & Variants",
    customers: "Customers",
  },
} as const;

export type TranslationKey = keyof typeof DICT.vi;

const ROLE_LABELS: Record<Locale, Record<string, string>> = {
  vi: {
    owner: "Chủ studio",
    manager: "Quản lý",
    staff: "Nhân viên",
    cashier: "Thu ngân",
  },
  en: {
    owner: "Owner",
    manager: "Manager",
    staff: "Staff",
    cashier: "Cashier",
  },
};

const STATUS_LABELS: Record<Locale, Record<string, string>> = {
  vi: {
    draft: "Nháp",
    confirmed: "Đã xác nhận",
    completed: "Hoàn thành",
    cancelled: "Đã hủy",
    in_production: "Đang xử lý ảnh",
    not_started: "Chưa bắt đầu",
    in_progress: "Đang thực hiện",
    ready_for_review: "Chờ duyệt ảnh",
    ready_for_delivery: "Sẵn sàng giao ảnh",
    delivered: "Đã giao ảnh",
    pending: "Đang chờ",
    processing: "Đang xử lý",
    processed: "Đã xử lý",
    failed_retryable: "Chờ thử lại",
    dead_letter: "Lỗi gửi (Dead-letter)",
    sent: "Đã gửi",
    failed: "Thất bại",
    available: "Sẵn sàng",
    reserved: "Đã giữ lịch",
    checked_out: "Đang cho thuê",
    cleaning: "Đang giặt ủi",
    maintenance: "Đang bảo trì",
    damaged: "Hư hỏng",
    lost: "Thất lạc",
    retired: "Ngừng sử dụng",
    in_studio: "Tại studio",
    with_customer: "Khách đang giữ",
    in_laundry: "Đang ở tiệm giặt",
    in_repair: "Đang sửa chữa",
    active: "Đang hoạt động",
    archived: "Đã lưu trữ",
    published: "Đã phát hành",
    open: "Đang mở",
    resolved: "Đã xử lý",
    unbilled_reference_only: "Tham khảo (chưa thanh toán)",
    new: "Mới",
    excellent: "Rất tốt",
    good: "Tốt",
    fair: "Trung bình",
    read: "Đã đọc",
    unread: "Chưa đọc",
  },
  en: {
    draft: "Draft",
    confirmed: "Confirmed",
    completed: "Completed",
    cancelled: "Cancelled",
    in_production: "In Production",
    not_started: "Not Started",
    in_progress: "In Progress",
    ready_for_review: "Ready for Review",
    ready_for_delivery: "Ready for Delivery",
    delivered: "Delivered",
    pending: "Pending",
    processing: "Processing",
    processed: "Processed",
    failed_retryable: "Retry Scheduled",
    dead_letter: "Dead-letter",
    sent: "Sent",
    failed: "Failed",
    available: "Available",
    reserved: "Reserved",
    checked_out: "Checked Out",
    cleaning: "Cleaning",
    maintenance: "Maintenance",
    damaged: "Damaged",
    lost: "Lost",
    retired: "Retired",
    in_studio: "In Studio",
    with_customer: "With Customer",
    in_laundry: "In Laundry",
    in_repair: "In Repair",
    active: "Active",
    archived: "Archived",
    published: "Published",
    open: "Open",
    resolved: "Resolved",
    unbilled_reference_only: "Reference only (unbilled)",
    new: "New",
    excellent: "Excellent",
    good: "Good",
    fair: "Fair",
    read: "Read",
    unread: "Unread",
  },
};

const RESOURCE_TYPE_LABELS: Record<Locale, Record<string, string>> = {
  vi: {
    studio_room: "Phòng chụp",
    photographer: "Nhiếp ảnh gia",
    makeup_artist: "Chuyên viên trang điểm",
    equipment: "Thiết bị",
    other: "Khác",
  },
  en: {
    studio_room: "Studio Room",
    photographer: "Photographer",
    makeup_artist: "Makeup Artist",
    equipment: "Equipment",
    other: "Other",
  },
};

export function formatRoleLabel(role: string, locale: Locale): string {
  return ROLE_LABELS[locale][role.toLowerCase()] ?? role;
}

export function formatStatusLabel(status: string, locale: Locale): string {
  return STATUS_LABELS[locale][status.toLowerCase()] ?? status;
}

export function formatResourceTypeLabel(resourceType: string, locale: Locale): string {
  return RESOURCE_TYPE_LABELS[locale][resourceType.toLowerCase()] ?? resourceType;
}

interface I18nContextValue {
  locale: Locale;
  setLocale: (next: Locale) => void;
  toggleLocale: () => void;
  t: (key: TranslationKey) => string;
  roleLabel: (role: string) => string;
  statusLabel: (status: string) => string;
  resourceTypeLabel: (type: string) => string;
}

const I18nContext = createContext<I18nContextValue | null>(null);

export function I18nProvider({ children }: { children: ReactNode }) {
  const [locale, setLocaleState] = useState<Locale>(readInitialLocale);

  const setLocale = useCallback((next: Locale) => {
    setLocaleState(next);
    try {
      window.localStorage.setItem(LOCALE_STORAGE_KEY, next);
    } catch {
      // Ignore storage errors
    }
  }, []);

  const toggleLocale = useCallback(() => {
    setLocale(locale === "vi" ? "en" : "vi");
  }, [locale, setLocale]);

  const value = useMemo<I18nContextValue>(
    () => ({
      locale,
      setLocale,
      toggleLocale,
      t: (key) => DICT[locale][key],
      roleLabel: (role) => formatRoleLabel(role, locale),
      statusLabel: (status) => formatStatusLabel(status, locale),
      resourceTypeLabel: (type) => formatResourceTypeLabel(type, locale),
    }),
    [locale, setLocale, toggleLocale],
  );

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export function useI18n(): I18nContextValue {
  const ctx = useContext(I18nContext);
  if (!ctx) {
    throw new Error("useI18n must be used inside I18nProvider");
  }
  return ctx;
}
