from enum import StrEnum


class RoleCode(StrEnum):
    OWNER = "owner"
    MANAGER = "manager"
    STAFF = "staff"
    CASHIER = "cashier"


class PermissionCode(StrEnum):
    TENANT_MEMBER_READ = "tenant.member:read"
    TENANT_MEMBER_MANAGE = "tenant.member:manage"
    TENANT_BRANDING_MANAGE = "tenant.branding:manage"
    RBAC_ROLE_READ = "rbac.role:read"
    RENTAL_CUSTOMER_READ = "rental.customer:read"
    RENTAL_CUSTOMER_WRITE = "rental.customer:write"
    RENTAL_CATALOG_READ = "rental.catalog:read"
    RENTAL_CATALOG_WRITE = "rental.catalog:write"
    RENTAL_ASSET_READ = "rental.asset:read"
    RENTAL_ASSET_WRITE = "rental.asset:write"
    RENTAL_ORDER_READ = "rental.order:read"
    RENTAL_ORDER_WRITE = "rental.order:write"
    RENTAL_ORDER_CONFIRM = "rental.order:confirm"
    RENTAL_RESERVATION_READ = "rental.reservation:read"
    RENTAL_RESERVATION_WRITE = "rental.reservation:write"
    RENTAL_RESERVATION_RELEASE = "rental.reservation:release"
    RENTAL_CUSTODY_MANAGE = "rental.custody:manage"
    RENTAL_INCIDENT_READ = "rental.incident:read"
    RENTAL_INCIDENT_WRITE = "rental.incident:write"
    RENTAL_INCIDENT_RESOLVE = "rental.incident:resolve"
    RENTAL_POLICY_MANAGE = "rental.policy:manage"
    FINANCE_LEDGER_READ = "finance.ledger:read"
    FINANCE_RECEIPT_RECORD = "finance.receipt:record"
    FINANCE_REFUND_REQUEST = "finance.refund:request"
    FINANCE_REFUND_APPROVE = "finance.refund:approve"
    FINANCE_REFUND_RECORD = "finance.refund:record"
    FINANCE_CHARGE_PROPOSE = "finance.charge:propose"
    FINANCE_CHARGE_DECIDE = "finance.charge:decide"
    FINANCE_REVERSAL_POST = "finance.reversal:post"
    FINANCE_SETTLEMENT_FINALIZE = "finance.settlement:finalize"
    PHOTO_ALBUM_READ = "photo.album:read"
    PHOTO_ALBUM_WRITE = "photo.album:write"
    PHOTO_ALBUM_PUBLISH = "photo.album:publish"
    PHOTO_ACCESS_MANAGE = "photo.access:manage"
    STUDIO_RESOURCE_READ = "studio.resource:read"
    STUDIO_RESOURCE_MANAGE = "studio.resource:manage"
    STUDIO_BOOKING_READ = "studio.booking:read"
    STUDIO_BOOKING_MANAGE = "studio.booking:manage"
    STUDIO_BOOKING_CONFIRM = "studio.booking:confirm"
    STUDIO_PACKAGE_READ = "studio.package:read"
    STUDIO_PACKAGE_MANAGE = "studio.package:manage"
    STUDIO_SERVICE_BOOKING_READ = "studio.service_booking:read"
    STUDIO_SERVICE_BOOKING_MANAGE = "studio.service_booking:manage"
    STUDIO_SERVICE_BOOKING_CONFIRM = "studio.service_booking:confirm"
    PHOTO_PRODUCTION_READ = "photo.production:read"
    PHOTO_PRODUCTION_MANAGE = "photo.production:manage"
    PHOTO_PRODUCTION_DELIVER = "photo.production:deliver"
    NOTIFICATION_READ = "notification:read"
    NOTIFICATION_MANAGE = "notification:manage"
    ANALYTICS_READ = "analytics:read"
    PUBLIC_SITE_MANAGE = "public_site:manage"
    PUBLIC_INQUIRY_READ = "public_inquiry:read"
    PUBLIC_INQUIRY_MANAGE = "public_inquiry:manage"
    PUBLIC_INQUIRY_CONVERT = "public_inquiry:convert"
    CUSTOMER_JOURNEY_READ = "customer_journey:read"
    CUSTOMER_JOURNEY_MANAGE = "customer_journey:manage"
    RENTAL_INQUIRY_READ = "rental.inquiry:read"
    RENTAL_INQUIRY_MANAGE = "rental.inquiry:manage"


ROLE_METADATA: dict[RoleCode, tuple[str, str]] = {
    RoleCode.OWNER: ("Owner", "Full studio administrative and operational access."),
    RoleCode.MANAGER: ("Manager", "Operational management of assets, reservations, and staff."),
    RoleCode.STAFF: ("Staff", "Front-desk reservation creation and catalog viewing."),
    RoleCode.CASHIER: ("Cashier", "Counter read-only visibility into rental catalog and bookings."),
}

PERMISSION_DESCRIPTIONS: dict[PermissionCode, str] = {
    PermissionCode.TENANT_MEMBER_READ: "View tenant memberships and assigned roles.",
    PermissionCode.TENANT_MEMBER_MANAGE: "Create, update, or disable tenant memberships.",
    PermissionCode.TENANT_BRANDING_MANAGE: (
        "Manage studio branding name, trusted logo reference, and controlled color palette."
    ),
    PermissionCode.RBAC_ROLE_READ: "View roles and capability permission mappings.",
    PermissionCode.RENTAL_CUSTOMER_READ: "View tenant-scoped customer records.",
    PermissionCode.RENTAL_CUSTOMER_WRITE: "Create or update tenant-scoped customer records.",
    PermissionCode.RENTAL_CATALOG_READ: "View rental product categories, products, and variants.",
    PermissionCode.RENTAL_CATALOG_WRITE: (
        "Create or update rental categories, products, and variants."
    ),
    PermissionCode.RENTAL_ASSET_READ: "View tenant-scoped rental assets.",
    PermissionCode.RENTAL_ASSET_WRITE: "Create or update tenant-scoped rental assets.",
    PermissionCode.RENTAL_ORDER_READ: "View tenant-scoped rental orders and items.",
    PermissionCode.RENTAL_ORDER_WRITE: "Create and edit draft rental orders and items.",
    PermissionCode.RENTAL_ORDER_CONFIRM: "Confirm rental orders (subject to policy approval).",
    PermissionCode.RENTAL_RESERVATION_READ: "View tenant-scoped asset reservations.",
    PermissionCode.RENTAL_RESERVATION_WRITE: "Create tenant-scoped asset reservations.",
    PermissionCode.RENTAL_RESERVATION_RELEASE: "Release active tenant-scoped reservations.",
    PermissionCode.RENTAL_CUSTODY_MANAGE: (
        "Manage physical asset handover, return, cleaning, and maintenance transitions."
    ),
    PermissionCode.RENTAL_INCIDENT_READ: "View operational rental incidents and booking impacts.",
    PermissionCode.RENTAL_INCIDENT_WRITE: (
        "Report late return, damage, loss, or maintenance issues."
    ),
    PermissionCode.RENTAL_INCIDENT_RESOLVE: (
        "Resolve operational rental incidents with audit reason."
    ),
    PermissionCode.RENTAL_POLICY_MANAGE: (
        "Create, edit, and publish tenant-specific rental policy versions."
    ),
    PermissionCode.FINANCE_LEDGER_READ: (
        "View tenant-scoped financial ledger accounts, entries, and order summaries."
    ),
    PermissionCode.FINANCE_RECEIPT_RECORD: (
        "Record manual cash or bank-transfer receipts in controlled non-production workflows."
    ),
    PermissionCode.FINANCE_REFUND_REQUEST: (
        "Submit refund requests linked to refundable deposit or prepayment obligations."
    ),
    PermissionCode.FINANCE_REFUND_APPROVE: (
        "Approve or reject submitted refund requests."
    ),
    PermissionCode.FINANCE_REFUND_RECORD: (
        "Record disbursement evidence for an approved refund request."
    ),
    PermissionCode.FINANCE_CHARGE_PROPOSE: (
        "Propose manual damage or late-return charges linked to operational incidents."
    ),
    PermissionCode.FINANCE_CHARGE_DECIDE: (
        "Approve or reject proposed damage or late-return charges."
    ),
    PermissionCode.FINANCE_REVERSAL_POST: (
        "Post append-only balancing reversal entries for erroneous ledger postings."
    ),
    PermissionCode.FINANCE_SETTLEMENT_FINALIZE: (
        "Finalize order financial settlement status from pending_settlement to settled."
    ),
    PermissionCode.PHOTO_ALBUM_READ: (
        "View tenant-scoped photo delivery albums, assets, and delivery audit events."
    ),
    PermissionCode.PHOTO_ALBUM_WRITE: (
        "Create/edit photo albums and upload, replace, or remove unpublished photo assets."
    ),
    PermissionCode.PHOTO_ALBUM_PUBLISH: (
        "Publish or archive photo delivery albums for customer delivery."
    ),
    PermissionCode.PHOTO_ACCESS_MANAGE: (
        "Generate and revoke customer album delivery access links."
    ),
    PermissionCode.STUDIO_RESOURCE_READ: (
        "View tenant-scoped studio locations, rooms, resources, and availability."
    ),
    PermissionCode.STUDIO_RESOURCE_MANAGE: (
        "Create, update, and record unavailability for studio rooms and resources."
    ),
    PermissionCode.STUDIO_BOOKING_READ: (
        "View tenant-scoped studio session bookings and schedules."
    ),
    PermissionCode.STUDIO_BOOKING_MANAGE: (
        "Create, update, cancel, and complete studio session bookings."
    ),
    PermissionCode.STUDIO_BOOKING_CONFIRM: (
        "Confirm studio bookings and atomically reserve assigned resources."
    ),
    PermissionCode.STUDIO_PACKAGE_READ: (
        "View tenant-scoped studio service packages, versions, and previews."
    ),
    PermissionCode.STUDIO_PACKAGE_MANAGE: (
        "Create, edit drafts, publish immutable versions, and archive studio service packages."
    ),
    PermissionCode.STUDIO_SERVICE_BOOKING_READ: (
        "View tenant-scoped studio service bookings, sessions, and package snapshots."
    ),
    PermissionCode.STUDIO_SERVICE_BOOKING_MANAGE: (
        "Create draft service bookings, reschedule, cancel, and complete sessions."
    ),
    PermissionCode.STUDIO_SERVICE_BOOKING_CONFIRM: (
        "Confirm studio service bookings and atomically reserve required resources."
    ),
    PermissionCode.PHOTO_PRODUCTION_READ: (
        "View tenant-scoped photo production jobs, tasks, progress, and delivery readiness."
    ),
    PermissionCode.PHOTO_PRODUCTION_MANAGE: (
        "Create photo production jobs, assign staff, update progress, link albums, and reopen."
    ),
    PermissionCode.PHOTO_PRODUCTION_DELIVER: (
        "Finalize verified customer photo delivery and operational service completion."
    ),
    PermissionCode.NOTIFICATION_READ: (
        "View tenant-scoped in-app notifications and unread state."
    ),
    PermissionCode.NOTIFICATION_MANAGE: (
        "Manage tenant notification preferences, inspect delivery failures, and resend."
    ),
    PermissionCode.ANALYTICS_READ: (
        "View tenant-scoped studio operations analytics, utilization, and workload dashboards."
    ),
    PermissionCode.PUBLIC_SITE_MANAGE: (
        "Configure, preview, publish, and unpublish the tenant's public studio website."
    ),
    PermissionCode.PUBLIC_INQUIRY_READ: (
        "View tenant-scoped incoming online booking inquiries from the public studio website."
    ),
    PermissionCode.PUBLIC_INQUIRY_MANAGE: (
        "Update consultation notes, assignee, and status on online booking inquiries."
    ),
    PermissionCode.PUBLIC_INQUIRY_CONVERT: (
        "Convert eligible online booking inquiries into draft studio service bookings."
    ),
    PermissionCode.CUSTOMER_JOURNEY_READ: (
        "View customer journey portal access links and status for tenant service bookings."
    ),
    PermissionCode.CUSTOMER_JOURNEY_MANAGE: (
        "Issue, replace, and revoke booking-scoped customer journey portal access links."
    ),
    PermissionCode.RENTAL_INQUIRY_READ: (
        "View incoming public DressRent costume rental inquiries."
    ),
    PermissionCode.RENTAL_INQUIRY_MANAGE: (
        "Update, assign, reject, and convert DressRent rental inquiries to draft orders."
    ),
}

ROLE_PERMISSION_MATRIX: dict[RoleCode, frozenset[PermissionCode]] = {
    RoleCode.OWNER: frozenset(
        {
            PermissionCode.TENANT_MEMBER_READ,
            PermissionCode.TENANT_MEMBER_MANAGE,
            PermissionCode.TENANT_BRANDING_MANAGE,
            PermissionCode.RBAC_ROLE_READ,
            PermissionCode.RENTAL_CUSTOMER_READ,
            PermissionCode.RENTAL_CUSTOMER_WRITE,
            PermissionCode.RENTAL_CATALOG_READ,
            PermissionCode.RENTAL_CATALOG_WRITE,
            PermissionCode.RENTAL_ASSET_READ,
            PermissionCode.RENTAL_ASSET_WRITE,
            PermissionCode.RENTAL_ORDER_READ,
            PermissionCode.RENTAL_ORDER_WRITE,
            PermissionCode.RENTAL_ORDER_CONFIRM,
            PermissionCode.RENTAL_RESERVATION_READ,
            PermissionCode.RENTAL_RESERVATION_WRITE,
            PermissionCode.RENTAL_RESERVATION_RELEASE,
            PermissionCode.RENTAL_CUSTODY_MANAGE,
            PermissionCode.RENTAL_INCIDENT_READ,
            PermissionCode.RENTAL_INCIDENT_WRITE,
            PermissionCode.RENTAL_INCIDENT_RESOLVE,
            PermissionCode.RENTAL_POLICY_MANAGE,
            PermissionCode.FINANCE_LEDGER_READ,
            PermissionCode.FINANCE_RECEIPT_RECORD,
            PermissionCode.FINANCE_REFUND_REQUEST,
            PermissionCode.FINANCE_REFUND_APPROVE,
            PermissionCode.FINANCE_REFUND_RECORD,
            PermissionCode.FINANCE_CHARGE_PROPOSE,
            PermissionCode.FINANCE_CHARGE_DECIDE,
            PermissionCode.FINANCE_REVERSAL_POST,
            PermissionCode.FINANCE_SETTLEMENT_FINALIZE,
            PermissionCode.PHOTO_ALBUM_READ,
            PermissionCode.PHOTO_ALBUM_WRITE,
            PermissionCode.PHOTO_ALBUM_PUBLISH,
            PermissionCode.PHOTO_ACCESS_MANAGE,
            PermissionCode.STUDIO_RESOURCE_READ,
            PermissionCode.STUDIO_RESOURCE_MANAGE,
            PermissionCode.STUDIO_BOOKING_READ,
            PermissionCode.STUDIO_BOOKING_MANAGE,
            PermissionCode.STUDIO_BOOKING_CONFIRM,
            PermissionCode.STUDIO_PACKAGE_READ,
            PermissionCode.STUDIO_PACKAGE_MANAGE,
            PermissionCode.STUDIO_SERVICE_BOOKING_READ,
            PermissionCode.STUDIO_SERVICE_BOOKING_MANAGE,
            PermissionCode.STUDIO_SERVICE_BOOKING_CONFIRM,
            PermissionCode.PHOTO_PRODUCTION_READ,
            PermissionCode.PHOTO_PRODUCTION_MANAGE,
            PermissionCode.PHOTO_PRODUCTION_DELIVER,
            PermissionCode.NOTIFICATION_READ,
            PermissionCode.NOTIFICATION_MANAGE,
            PermissionCode.ANALYTICS_READ,
            PermissionCode.PUBLIC_SITE_MANAGE,
            PermissionCode.PUBLIC_INQUIRY_READ,
            PermissionCode.PUBLIC_INQUIRY_MANAGE,
            PermissionCode.PUBLIC_INQUIRY_CONVERT,
            PermissionCode.CUSTOMER_JOURNEY_READ,
            PermissionCode.CUSTOMER_JOURNEY_MANAGE,
            PermissionCode.RENTAL_INQUIRY_READ,
            PermissionCode.RENTAL_INQUIRY_MANAGE,
        }
    ),
    RoleCode.MANAGER: frozenset(
        {
            PermissionCode.TENANT_MEMBER_READ,
            PermissionCode.RBAC_ROLE_READ,
            PermissionCode.RENTAL_CUSTOMER_READ,
            PermissionCode.RENTAL_CUSTOMER_WRITE,
            PermissionCode.RENTAL_CATALOG_READ,
            PermissionCode.RENTAL_CATALOG_WRITE,
            PermissionCode.RENTAL_ASSET_READ,
            PermissionCode.RENTAL_ASSET_WRITE,
            PermissionCode.RENTAL_ORDER_READ,
            PermissionCode.RENTAL_ORDER_WRITE,
            PermissionCode.RENTAL_ORDER_CONFIRM,
            PermissionCode.RENTAL_RESERVATION_READ,
            PermissionCode.RENTAL_RESERVATION_WRITE,
            PermissionCode.RENTAL_RESERVATION_RELEASE,
            PermissionCode.RENTAL_CUSTODY_MANAGE,
            PermissionCode.RENTAL_INCIDENT_READ,
            PermissionCode.RENTAL_INCIDENT_WRITE,
            PermissionCode.RENTAL_INCIDENT_RESOLVE,
            PermissionCode.FINANCE_LEDGER_READ,
            PermissionCode.FINANCE_RECEIPT_RECORD,
            PermissionCode.FINANCE_REFUND_REQUEST,
            PermissionCode.FINANCE_REFUND_APPROVE,
            PermissionCode.FINANCE_REFUND_RECORD,
            PermissionCode.FINANCE_CHARGE_PROPOSE,
            PermissionCode.FINANCE_CHARGE_DECIDE,
            PermissionCode.FINANCE_SETTLEMENT_FINALIZE,
            PermissionCode.PHOTO_ALBUM_READ,
            PermissionCode.PHOTO_ALBUM_WRITE,
            PermissionCode.PHOTO_ALBUM_PUBLISH,
            PermissionCode.PHOTO_ACCESS_MANAGE,
            PermissionCode.STUDIO_RESOURCE_READ,
            PermissionCode.STUDIO_RESOURCE_MANAGE,
            PermissionCode.STUDIO_BOOKING_READ,
            PermissionCode.STUDIO_BOOKING_MANAGE,
            PermissionCode.STUDIO_BOOKING_CONFIRM,
            PermissionCode.STUDIO_PACKAGE_READ,
            PermissionCode.STUDIO_PACKAGE_MANAGE,
            PermissionCode.STUDIO_SERVICE_BOOKING_READ,
            PermissionCode.STUDIO_SERVICE_BOOKING_MANAGE,
            PermissionCode.STUDIO_SERVICE_BOOKING_CONFIRM,
            PermissionCode.PHOTO_PRODUCTION_READ,
            PermissionCode.PHOTO_PRODUCTION_MANAGE,
            PermissionCode.PHOTO_PRODUCTION_DELIVER,
            PermissionCode.NOTIFICATION_READ,
            PermissionCode.NOTIFICATION_MANAGE,
            PermissionCode.ANALYTICS_READ,
            PermissionCode.PUBLIC_INQUIRY_READ,
            PermissionCode.PUBLIC_INQUIRY_MANAGE,
            PermissionCode.PUBLIC_INQUIRY_CONVERT,
            PermissionCode.CUSTOMER_JOURNEY_READ,
            PermissionCode.CUSTOMER_JOURNEY_MANAGE,
            PermissionCode.RENTAL_INQUIRY_READ,
            PermissionCode.RENTAL_INQUIRY_MANAGE,
        }
    ),
    RoleCode.STAFF: frozenset(
        {
            PermissionCode.RBAC_ROLE_READ,
            PermissionCode.RENTAL_CUSTOMER_READ,
            PermissionCode.RENTAL_CUSTOMER_WRITE,
            PermissionCode.RENTAL_CATALOG_READ,
            PermissionCode.RENTAL_ASSET_READ,
            PermissionCode.RENTAL_ORDER_READ,
            PermissionCode.RENTAL_ORDER_WRITE,
            PermissionCode.RENTAL_RESERVATION_READ,
            PermissionCode.RENTAL_RESERVATION_WRITE,
            PermissionCode.RENTAL_CUSTODY_MANAGE,
            PermissionCode.RENTAL_INCIDENT_READ,
            PermissionCode.RENTAL_INCIDENT_WRITE,
            PermissionCode.FINANCE_REFUND_REQUEST,
            PermissionCode.FINANCE_CHARGE_PROPOSE,
            PermissionCode.PHOTO_ALBUM_READ,
            PermissionCode.PHOTO_ALBUM_WRITE,
            PermissionCode.STUDIO_RESOURCE_READ,
            PermissionCode.STUDIO_BOOKING_READ,
            PermissionCode.STUDIO_BOOKING_MANAGE,
            PermissionCode.STUDIO_PACKAGE_READ,
            PermissionCode.STUDIO_SERVICE_BOOKING_READ,
            PermissionCode.STUDIO_SERVICE_BOOKING_MANAGE,
            PermissionCode.PHOTO_PRODUCTION_READ,
            PermissionCode.PHOTO_PRODUCTION_MANAGE,
            PermissionCode.NOTIFICATION_READ,
            PermissionCode.PUBLIC_INQUIRY_READ,
            PermissionCode.PUBLIC_INQUIRY_MANAGE,
            PermissionCode.PUBLIC_INQUIRY_CONVERT,
            PermissionCode.CUSTOMER_JOURNEY_READ,
            PermissionCode.RENTAL_INQUIRY_READ,
            PermissionCode.RENTAL_INQUIRY_MANAGE,
        }
    ),
    RoleCode.CASHIER: frozenset(
        {
            PermissionCode.RBAC_ROLE_READ,
            PermissionCode.RENTAL_CUSTOMER_READ,
            PermissionCode.RENTAL_CATALOG_READ,
            PermissionCode.RENTAL_ASSET_READ,
            PermissionCode.RENTAL_ORDER_READ,
            PermissionCode.RENTAL_RESERVATION_READ,
            PermissionCode.RENTAL_INCIDENT_READ,
            PermissionCode.FINANCE_LEDGER_READ,
            PermissionCode.FINANCE_RECEIPT_RECORD,
            PermissionCode.FINANCE_REFUND_REQUEST,
            PermissionCode.FINANCE_REFUND_RECORD,
            PermissionCode.PHOTO_ALBUM_READ,
            PermissionCode.STUDIO_RESOURCE_READ,
            PermissionCode.STUDIO_BOOKING_READ,
            PermissionCode.STUDIO_PACKAGE_READ,
            PermissionCode.STUDIO_SERVICE_BOOKING_READ,
            PermissionCode.PHOTO_PRODUCTION_READ,
            PermissionCode.NOTIFICATION_READ,
        }
    ),
}
