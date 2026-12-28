import {
  createContext,
  useCallback,
  useContext,
  useEffect,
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
    restoringSession: "Đang khôi phục phiên đăng nhập…",
    skipToMain: "Chuyển đến nội dung chính",
    openMenu: "Mở menu điều hướng",
    closeMenu: "Đóng menu",
    collapseSidebar: "Thu gọn thanh bên",
    expandSidebar: "Mở rộng thanh bên",
    notificationsShortcut: "Thông báo",
    // Sidebar section headings (MVP v0.1 Photography Studio)
    secOperations: "Không gian làm việc",
    secStudioPhoto: "Quy trình chụp & ảnh",
    secDressRent: "Nâng cao (DressRent)",
    secAdmin: "Quản lý",
    // Primary hubs (<= 5 per role in MVP v0.1)
    hubToday: "Hôm nay",
    hubMyWork: "Hôm nay",
    hubCashier: "Thu ngân",
    hubBookings: "Lịch chụp",
    hubCustomers: "Khách hàng",
    hubPhotos: "Hậu kỳ & Giao ảnh",
    hubDressRent: "Trang phục DressRent",
    hubAdmin: "Quản lý studio",
    advancedToggleShow: "Mô-đun nâng cao",
    advancedToggleHide: "Ẩn mô-đun nâng cao",
    advancedBannerNotice:
      "Khu vực nâng cao (DressRent & Tài chính). Quyền truy cập luôn được kiểm soát ở máy chủ.",
    // Contextual sub-tabs
    tabAnalytics: "Tổng quan hôm nay",
    tabMyWork: "Công việc của tôi",
    tabNotifications: "Thông báo",
    tabServiceBookings: "Đặt lịch chụp",
    tabInquiries: "Yêu cầu đặt lịch",
    tabRentalInquiries: "Yêu cầu thuê đồ",
    tabStudio: "Phòng & Nhân sự",
    tabCustomers: "Danh sách khách hàng",
    tabPackages: "Gói chụp",
    tabProduction: "Hậu kỳ ảnh",
    tabPhotos: "Album & Giao khách",
    tabCalendar: "Lịch trống trang phục",
    tabCustody: "Bàn giao & Sự cố",
    tabOrders: "Đơn thuê nháp",
    tabCatalog: "Kho trang phục",
    tabFinance: "Sổ tài chính",
    tabStaff: "Nhân sự & Lời mời",
    tabBranding: "Thương hiệu",
    tabWebsite: "Website studio",
    tabPolicy: "Chính sách thuê",
    tabSessions: "Phiên đăng nhập",
    // Customers Page
    custDirectoryTitle: "Khách hàng Studio",
    custDirectorySubtitle:
      "Lưu thông tin khách hàng và tạo nhanh lịch chụp mà không cần nhập lại dữ liệu.",
    custNamePlaceholder: "Họ và tên khách hàng",
    custPhonePlaceholder: "Số điện thoại (VD: 0909123456)",
    custEmailPlaceholder: "Email (tùy chọn)",
    custNotesPlaceholder: "Ghi chú nhu cầu chụp (tùy chọn)",
    custAddBtn: "+ Thêm khách hàng",
    custCreatedPrefix: "Đã thêm khách hàng",
    custListHeading: "Danh sách khách hàng",
    custSearchPlaceholder: "Tìm theo tên hoặc số điện thoại...",
    custEmpty: "Chưa có khách hàng nào.",
    custColName: "Khách hàng",
    custColPhone: "Số điện thoại",
    custColEmail: "Email",
    custColBookings: "Lịch chụp",
    custColAlbums: "Album ảnh",
    custColAction: "Thao tác",
    custBookShootBtn: "Đặt lịch chụp →",
    // My Work upcoming sessions
    myWorkUpcomingShoots: "Buổi chụp sắp tới",
    myWorkNoShoots: "Chưa có buổi chụp đã xác nhận sắp tới.",
    // Contextual workflow actions
    btnStartProduction: "Bắt đầu hậu kỳ →",
    btnOpenAlbum: "Mở album giao ảnh →",
    btnCreateAlbum: "+ Tạo album giao ảnh",
    btnBackToProduction: "← Quay lại Hậu kỳ",
    btnQuickAddCustomer: "+ Khách mới",
    btnHideQuickCustomer: "Đóng",
    // Operations Dashboard & Today Hub
    dashTitle: "Hôm nay tại Studio",
    dashSubtitle:
      "Lịch chụp, đơn cần xác nhận, tiến độ hậu kỳ và cảnh báo ưu tiên trong ngày.",
    dashDisclaimer:
      "Chỉ số vận hành nội bộ — StudioFlow chưa ghi nhận doanh thu hay lợi nhuận đối soát từ phiếu thu thủ công hoặc giá tham khảo.",
    dashQuickActions: "Thao tác nhanh hôm nay",
    qaNewBooking: "Đặt lịch chụp mới",
    qaProduction: "Hậu kỳ ảnh",
    qaPhotoDelivery: "Giao ảnh khách",
    qaCustody: "Kiểm tra sự cố & trả trễ",
    todayShootsSection: "Lịch chụp hôm nay & sắp tới",
    todayShootsSubtitle: "Theo dõi giờ chụp, ekip phụ trách và các lịch nháp cần xác nhận.",
    todayGroupNow: "Hôm nay",
    todayGroupDrafts: "Lịch nháp cần xác nhận",
    todayGroupUpcoming: "Sắp tới",
    todayNoShootsTitle: "Chưa có buổi chụp nào hôm nay hoặc sắp tới",
    todayNoShootsDesc: "Tạo lịch chụp mới để giữ phòng chụp và phân công nhiếp ảnh gia.",
    todayOpenBooking: "Mở lịch",
    todayReviewDraft: "Xem & xác nhận",
    todayProductionSection: "Hậu kỳ đang chạy",
    todayProductionSubtitle: "Tiến độ chỉnh ảnh và trạng thái sẵn sàng giao khách.",
    todayNoProdTitle: "Không có đơn hậu kỳ nào đang chờ",
    todayNoProdDesc: "Khi buổi chụp hoàn thành, đơn hậu kỳ mới sẽ xuất hiện tại đây.",
    todayTasksLeft: "việc còn lại",
    todayPhotosEdited: "ảnh đã chỉnh",
    todayAssignedToMe: "Giao cho tôi",
    todayNextActionHint: "Bước tiếp theo",
    todayRetry: "Thử lại",
    todayViewAllBookings: "Xem tất cả lịch",
    todayViewAllProd: "Mở bảng hậu kỳ",
    todayAnalyticsTitle: "Báo cáo hiệu suất & Bộ lọc vận hành",
    todayAnalyticsSummary: "Xem chi tiết hiệu suất tài nguyên & khối lượng hậu kỳ",
    todayAnalyticsHide: "Ẩn chi tiết hiệu suất tài nguyên & khối lượng hậu kỳ",
    todayAnalyticsNote:
      "Tỷ lệ sử dụng được tính từ thời lượng buổi chụp đã xác nhận hoặc hoàn thành (không tính lịch nháp hoặc đã hủy).",
    colResourceCode: "Mã",
    colResourceName: "Tài nguyên",
    colSessionsCount: "Buổi chụp",
    colBookedMinutes: "Đã đặt / Tối đa (phút)",
    colUtilizationPct: "Hiệu suất",
    colConflicts: "Xung đột",
    colStaffName: "Nhân sự",
    colActiveJobs: "Đang xử lý",
    colDeliveredJobs: "Đã giao",
    prodActiveLinks: "Link đang mở",
    prodDownloads: "Lượt tải",
    prodFavorites: "Ảnh yêu thích",
    unassignedLabel: "Chưa phân công",
    severityHigh: "Khẩn cấp",
    severityMedium: "Cần chú ý",
    severityLow: "Thông tin",
    startDate: "Từ ngày",
    endDate: "Đến ngày",
    resourceType: "Loại tài nguyên",
    allResourceTypes: "Tất cả tài nguyên",
    applyFilters: "Áp dụng bộ lọc",
    loadingMetrics: "Đang tải dữ liệu vận hành…",
    kpiUpcoming7d: "Lịch chụp 7 ngày tới",
    kpiDistinctServiceBookings: "Tổng lịch dịch vụ",
    kpiActiveProd: "Đơn hậu kỳ đang chạy",
    kpiReadyForDelivery: "Sẵn sàng giao",
    kpiAvgTurnaround: "TB hoàn thiện",
    kpiOverdueReturns: "Trang phục trả trễ",
    kpiOpenIncidents: "Sự cố đang mở",
    kpiNotifHealth: "Thông báo chưa đọc",
    kpiUnread: "chưa đọc",
    kpiDeadLetter: "Lỗi gửi",
    resourceUtilization: "Hiệu suất sử dụng tài nguyên",
    prodWorkloadTitle: "Khối lượng xử lý ảnh theo nhân sự",
    attentionItemsTitle: "Cần xử lý ngay",
    attentionItemsSubtitle: "Các cảnh báo ưu tiên ảnh hưởng đến lịch chụp hoặc bàn giao.",
    noUrgentAlerts: "Không có cảnh báo khẩn cấp nào lúc này.",
    noUrgentAlertsDesc: "Mọi lịch chụp và trang phục hiện đang vận hành ổn định.",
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
    myWorkSubtitle: "Lịch chụp sắp tới, đơn hậu kỳ đang phụ trách và thông báo mới cần xử lý.",
    myWorkOpenJobs: "Đơn hậu kỳ đang thực hiện",
    myWorkNoJobs: "Chưa có đơn hậu kỳ nào đang mở.",
    myWorkNoJobsDesc: "Khi studio tạo đơn hậu kỳ mới, danh sách công việc sẽ hiển thị tại đây.",
    myWorkUnreadNotifs: "Thông báo chưa đọc",
    myWorkNoUnread: "Bạn đã đọc hết thông báo hôm nay.",
    myWorkNoUnreadDesc: "Các cập nhật lịch chụp và giao ảnh mới sẽ xuất hiện tại đây.",
    markReadShort: "Đã đọc",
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
    restoringSession: "Restoring session…",
    skipToMain: "Skip to main content",
    openMenu: "Open navigation menu",
    closeMenu: "Close menu",
    collapseSidebar: "Collapse sidebar",
    expandSidebar: "Expand sidebar",
    notificationsShortcut: "Notifications",
    secOperations: "Workspace",
    secStudioPhoto: "Photo Workflow",
    secDressRent: "Advanced (DressRent)",
    secAdmin: "Studio",
    hubToday: "Today",
    hubMyWork: "Today",
    hubCashier: "Cashier",
    hubBookings: "Shoot Schedule",
    hubCustomers: "Customers",
    hubPhotos: "Post & Delivery",
    hubDressRent: "DressRent",
    hubAdmin: "Studio Settings",
    advancedToggleShow: "Advanced modules",
    advancedToggleHide: "Hide advanced modules",
    advancedBannerNotice:
      "Advanced modules (DressRent & Finance). Access control is strictly enforced server-side.",
    tabAnalytics: "Today Overview",
    tabMyWork: "My Work",
    tabNotifications: "Notifications",
    tabServiceBookings: "Photo Bookings",
    tabInquiries: "Booking Inquiries",
    tabStudio: "Rooms & Crew",
    tabCustomers: "Customer Directory",
    tabPackages: "Photo Packages",
    tabRentalInquiries: "Rental Inquiries",
    tabProduction: "Photo Production",
    tabPhotos: "Albums & Delivery",
    tabCalendar: "Availability Calendar",
    tabCustody: "Custody & Incidents",
    tabOrders: "Draft Orders",
    tabCatalog: "Costume Inventory",
    tabFinance: "Finance & Settlement",
    tabStaff: "Staff & Invites",
    tabBranding: "Studio Branding",
    tabWebsite: "Public Website",
    tabPolicy: "Rental Policy",
    tabSessions: "Sessions",
    custDirectoryTitle: "Studio Customers",
    custDirectorySubtitle:
      "Keep customer contacts organized and jump directly into booking a photo session.",
    custNamePlaceholder: "Customer full name",
    custPhonePlaceholder: "Phone number (e.g. 0909123456)",
    custEmailPlaceholder: "Email (optional)",
    custNotesPlaceholder: "Session notes (optional)",
    custAddBtn: "+ Add Customer",
    custCreatedPrefix: "Added customer",
    custListHeading: "Customer List",
    custSearchPlaceholder: "Search by name or phone...",
    custEmpty: "No customers recorded yet.",
    custColName: "Customer",
    custColPhone: "Phone",
    custColEmail: "Email",
    custColBookings: "Bookings",
    custColAlbums: "Albums",
    custColAction: "Action",
    custBookShootBtn: "Book Shoot →",
    myWorkUpcomingShoots: "Upcoming Photo Sessions",
    myWorkNoShoots: "No upcoming confirmed photo sessions.",
    btnStartProduction: "Start Production →",
    btnOpenAlbum: "Open Delivery Album →",
    btnCreateAlbum: "+ Create Delivery Album",
    btnBackToProduction: "← Back to Production",
    btnQuickAddCustomer: "+ New Customer",
    btnHideQuickCustomer: "Close",
    dashTitle: "Today at the Studio",
    dashSubtitle:
      "Daily shoots, bookings needing confirmation, active post-production, and priority alerts.",
    dashDisclaimer:
      "Operational metrics only — StudioFlow does not report verified revenue or profit from manual receipts or package reference prices.",
    dashQuickActions: "Quick Actions",
    qaNewBooking: "New Photo Booking",
    qaProduction: "Photo Production",
    qaPhotoDelivery: "Album Delivery",
    qaCustody: "Inspect Overdue & Incidents",
    todayShootsSection: "Today & Upcoming Shoots",
    todayShootsSubtitle: "Session times, assigned crew, and draft bookings awaiting confirmation.",
    todayGroupNow: "Today",
    todayGroupDrafts: "Drafts awaiting confirmation",
    todayGroupUpcoming: "Upcoming",
    todayNoShootsTitle: "No shoots scheduled today or upcoming",
    todayNoShootsDesc: "Create a booking to reserve rooms and assign your photo crew.",
    todayOpenBooking: "Open booking",
    todayReviewDraft: "Review & confirm",
    todayProductionSection: "Active Post-Production",
    todayProductionSubtitle: "Editing progress and delivery readiness.",
    todayNoProdTitle: "No open post-production jobs",
    todayNoProdDesc: "Completed photo sessions will appear here once production begins.",
    todayTasksLeft: "tasks left",
    todayPhotosEdited: "edited",
    todayAssignedToMe: "Assigned to me",
    todayNextActionHint: "Next step",
    todayRetry: "Retry",
    todayViewAllBookings: "All bookings",
    todayViewAllProd: "Production board",
    todayAnalyticsTitle: "Operations Analytics & Filters",
    todayAnalyticsSummary: "View detailed resource utilization & staff production workload",
    todayAnalyticsHide: "Hide detailed resource utilization & staff production workload",
    todayAnalyticsNote:
      "Utilization is calculated from confirmed or completed booked minutes (draft and cancelled bookings are excluded).",
    colResourceCode: "Code",
    colResourceName: "Resource",
    colSessionsCount: "Sessions",
    colBookedMinutes: "Booked / Max (min)",
    colUtilizationPct: "Utilization",
    colConflicts: "Conflicts",
    colStaffName: "Staff",
    colActiveJobs: "Active",
    colDeliveredJobs: "Delivered",
    prodActiveLinks: "Active links",
    prodDownloads: "Downloads",
    prodFavorites: "Favorites",
    unassignedLabel: "Unassigned",
    severityHigh: "Urgent",
    severityMedium: "Attention",
    severityLow: "Info",
    startDate: "Start Date",
    endDate: "End Date",
    resourceType: "Resource Type",
    allResourceTypes: "All Resource Types",
    applyFilters: "Apply Filters",
    loadingMetrics: "Loading operations data…",
    kpiUpcoming7d: "Upcoming shoots (7d)",
    kpiDistinctServiceBookings: "Service bookings",
    kpiActiveProd: "Active production jobs",
    kpiReadyForDelivery: "Ready to deliver",
    kpiAvgTurnaround: "Avg turnaround",
    kpiOverdueReturns: "Overdue returns",
    kpiOpenIncidents: "Open incidents",
    kpiNotifHealth: "Unread notifications",
    kpiUnread: "unread",
    kpiDeadLetter: "Failed sends",
    resourceUtilization: "Resource Utilization",
    prodWorkloadTitle: "Photo Production Workload by Staff",
    attentionItemsTitle: "Needs Attention Now",
    attentionItemsSubtitle: "Priority alerts affecting sessions, returns, or delivery.",
    noUrgentAlerts: "No urgent operational alerts right now.",
    noUrgentAlertsDesc: "All scheduled sessions and assets are currently on track.",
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
    myWorkSubtitle: "Your upcoming photo sessions, active production jobs, and unread updates.",
    myWorkOpenJobs: "Open Photo Production Jobs",
    myWorkNoJobs: "No open photo production jobs right now.",
    myWorkNoJobsDesc: "New production jobs assigned to the studio will appear here.",
    myWorkUnreadNotifs: "Unread Notifications",
    myWorkNoUnread: "All notifications have been read.",
    myWorkNoUnreadDesc: "New booking and delivery updates will show up here.",
    markReadShort: "Mark read",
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

const ATTENTION_CATEGORY_LABELS: Record<Locale, Record<string, string>> = {
  vi: {
    overdue_rental_return: "Trả trang phục quá hạn",
    overdue_return: "Trả trang phục quá hạn",
    blocking_incident: "Sự cố ảnh hưởng lịch",
    open_incident: "Sự cố cần xử lý",
    maintenance_conflict: "Xung đột lịch bảo trì",
    scheduling_conflict: "Xung đột lịch chụp",
    production_waiting_delivery: "Chờ giao ảnh khách",
    production_ready: "Sẵn sàng giao ảnh",
    expiring_album_link: "Link nhận ảnh sắp hết hạn",
    notification_dead_letter: "Lỗi gửi thông báo",
  },
  en: {
    overdue_rental_return: "Overdue Rental Return",
    overdue_return: "Overdue Rental Return",
    blocking_incident: "Blocking Incident",
    open_incident: "Open Incident",
    maintenance_conflict: "Maintenance Conflict",
    scheduling_conflict: "Scheduling Conflict",
    production_waiting_delivery: "Ready for Photo Delivery",
    production_ready: "Ready for Delivery",
    expiring_album_link: "Expiring Album Link",
    notification_dead_letter: "Notification Delivery Error",
  },
};

const NOTIFICATION_EVENT_LABELS: Record<Locale, Record<string, string>> = {
  vi: {
    studio_booking_confirmed: "Đã xác nhận lịch chụp",
    studio_booking_rescheduled: "Đã đổi giờ chụp",
    studio_booking_cancelled: "Đã hủy lịch chụp",
    photo_production_ready_for_delivery: "Ảnh sẵn sàng giao khách",
    photo_album_access_link_issued: "Đã tạo link giao ảnh",
    photo_album_access_expiring: "Link giao ảnh sắp hết hạn",
    photo_delivery_completed: "Hoàn tất giao ảnh",
    rental_return_overdue: "Nhắc trả trang phục quá hạn",
  },
  en: {
    studio_booking_confirmed: "Booking Confirmed",
    studio_booking_rescheduled: "Booking Rescheduled",
    studio_booking_cancelled: "Booking Cancelled",
    photo_production_ready_for_delivery: "Ready for Delivery",
    photo_album_access_link_issued: "Album Link Issued",
    photo_album_access_expiring: "Album Link Expiring",
    photo_delivery_completed: "Delivery Completed",
    rental_return_overdue: "Overdue Return Reminder",
  },
};

export function formatAttentionCategoryLabel(category: string, locale: Locale): string {
  return ATTENTION_CATEGORY_LABELS[locale][category.toLowerCase()] ?? category;
}

export function formatNotificationEventLabel(eventType: string, locale: Locale): string {
  return NOTIFICATION_EVENT_LABELS[locale][eventType.toLowerCase()] ?? eventType;
}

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
  attentionCategoryLabel: (category: string) => string;
  notificationEventLabel: (eventType: string) => string;
}

const I18nContext = createContext<I18nContextValue | null>(null);

export function I18nProvider({ children }: { children: ReactNode }) {
  const [locale, setLocaleState] = useState<Locale>(readInitialLocale);

  useEffect(() => {
    document.documentElement.lang = locale;
  }, [locale]);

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
      attentionCategoryLabel: (cat) => formatAttentionCategoryLabel(cat, locale),
      notificationEventLabel: (ev) => formatNotificationEventLabel(ev, locale),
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
