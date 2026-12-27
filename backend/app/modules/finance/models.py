from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class FinancialAccountType(StrEnum):
    ASSET = "asset"
    LIABILITY = "liability"
    REVENUE = "revenue"
    CONTRA_REVENUE = "contra_revenue"


class NormalBalance(StrEnum):
    DEBIT = "debit"
    CREDIT = "credit"


class LedgerDirection(StrEnum):
    DEBIT = "debit"
    CREDIT = "credit"


class FinancialAccountCode(StrEnum):
    """Canonical tenant-scoped double-entry chart of accounts."""

    CASH_CLEARING = "CASH_CLEARING"
    BANK_TRANSFER_CLEARING = "BANK_TRANSFER_CLEARING"
    AR_RENTAL_RECEIVABLE = "AR_RENTAL_RECEIVABLE"
    LIABILITY_RESERVATION_DEPOSIT = "LIABILITY_RESERVATION_DEPOSIT"
    LIABILITY_RENTAL_PREPAYMENT = "LIABILITY_RENTAL_PREPAYMENT"
    LIABILITY_SECURITY_DEPOSIT = "LIABILITY_SECURITY_DEPOSIT"
    REVENUE_RENTAL = "REVENUE_RENTAL"
    REVENUE_DAMAGE_CHARGE = "REVENUE_DAMAGE_CHARGE"
    REVENUE_LATE_CHARGE = "REVENUE_LATE_CHARGE"


AccountSeedSpec = tuple[FinancialAccountCode, str, FinancialAccountType, NormalBalance]

CANONICAL_ACCOUNTS: tuple[AccountSeedSpec, ...] = (
    (
        FinancialAccountCode.CASH_CLEARING,
        "Cash Clearing (Manual Unverified)",
        FinancialAccountType.ASSET,
        NormalBalance.DEBIT,
    ),
    (
        FinancialAccountCode.BANK_TRANSFER_CLEARING,
        "Bank Transfer Clearing (Manual Unverified)",
        FinancialAccountType.ASSET,
        NormalBalance.DEBIT,
    ),
    (
        FinancialAccountCode.AR_RENTAL_RECEIVABLE,
        "Accounts Receivable — Rental & Approved Charges",
        FinancialAccountType.ASSET,
        NormalBalance.DEBIT,
    ),
    (
        FinancialAccountCode.LIABILITY_RESERVATION_DEPOSIT,
        "Customer Reservation Deposits Held",
        FinancialAccountType.LIABILITY,
        NormalBalance.CREDIT,
    ),
    (
        FinancialAccountCode.LIABILITY_RENTAL_PREPAYMENT,
        "Customer Rental Prepayments Held",
        FinancialAccountType.LIABILITY,
        NormalBalance.CREDIT,
    ),
    (
        FinancialAccountCode.LIABILITY_SECURITY_DEPOSIT,
        "Refundable Security Deposits Held",
        FinancialAccountType.LIABILITY,
        NormalBalance.CREDIT,
    ),
    (
        FinancialAccountCode.REVENUE_RENTAL,
        "Rental Service Revenue Obligation",
        FinancialAccountType.REVENUE,
        NormalBalance.CREDIT,
    ),
    (
        FinancialAccountCode.REVENUE_DAMAGE_CHARGE,
        "Approved Damage Compensation Charge",
        FinancialAccountType.REVENUE,
        NormalBalance.CREDIT,
    ),
    (
        FinancialAccountCode.REVENUE_LATE_CHARGE,
        "Approved Late Return Charge",
        FinancialAccountType.REVENUE,
        NormalBalance.CREDIT,
    ),
)


class FinancialCategory(StrEnum):
    """Separated DressRent financial concepts including explicit liability allocations."""

    RENTAL_CHARGE = "rental_charge"
    RESERVATION_DEPOSIT = "reservation_deposit"
    RENTAL_PREPAYMENT = "rental_prepayment"
    SECURITY_DEPOSIT = "security_deposit"
    DEPOSIT_ALLOCATION = "deposit_allocation"
    PREPAYMENT_APPLICATION = "prepayment_application"
    DAMAGE_CHARGE = "damage_charge"
    LATE_CHARGE = "late_charge"
    REFUND = "refund"
    REVERSAL = "reversal"


class LedgerOperationType(StrEnum):
    POST_RENTAL_CHARGE = "post_rental_charge"
    RECORD_RESERVATION_DEPOSIT_RECEIPT = "record_reservation_deposit_receipt"
    RECORD_RENTAL_PREPAYMENT_RECEIPT = "record_rental_prepayment_receipt"
    RECORD_SECURITY_DEPOSIT_RECEIPT = "record_security_deposit_receipt"
    ALLOCATE_RESERVATION_DEPOSIT = "allocate_reservation_deposit"
    APPLY_RENTAL_PREPAYMENT = "apply_rental_prepayment"
    POST_APPROVED_DAMAGE_CHARGE = "post_approved_damage_charge"
    POST_APPROVED_LATE_CHARGE = "post_approved_late_charge"
    RECORD_REFUND = "record_refund"
    POST_REVERSAL = "post_reversal"


class PaymentVerificationStatus(StrEnum):
    INTERNAL_OBLIGATION = "internal_obligation"
    MANUALLY_RECORDED_UNVERIFIED = "manually_recorded_unverified"
    VERIFIED_EXTERNAL = "verified_external"


class FinancialIdempotencyStatus(StrEnum):
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class PaymentMethod(StrEnum):
    CASH = "cash"
    BANK_TRANSFER = "bank_transfer"


class ManualReceiptCategory(StrEnum):
    RESERVATION_DEPOSIT = "reservation_deposit"
    RENTAL_PREPAYMENT = "rental_prepayment"
    SECURITY_DEPOSIT = "security_deposit"


class AllocationSourceCategory(StrEnum):
    """Only reservation deposits and rental prepayments may be explicitly allocated to AR.

    Refundable security deposits are intentionally excluded and can NEVER be auto-allocated.
    """

    RESERVATION_DEPOSIT = "reservation_deposit"
    RENTAL_PREPAYMENT = "rental_prepayment"


class RefundRequestStatus(StrEnum):
    REQUESTED = "requested"
    APPROVED = "approved"
    REJECTED = "rejected"
    RECORDED_AS_REFUNDED = "recorded_as_refunded"


class ProposedChargeType(StrEnum):
    DAMAGE_CHARGE = "damage_charge"
    LATE_CHARGE = "late_charge"


class ProposedChargeStatus(StrEnum):
    PROPOSED = "proposed"
    APPROVED = "approved"
    REJECTED = "rejected"


class FinancialAccount(Base):
    __tablename__ = "financial_accounts"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_financial_accounts_tenant_id_id"),
        UniqueConstraint("tenant_id", "code", name="uq_financial_accounts_tenant_code"),
        CheckConstraint(
            "account_type IN ('asset', 'liability', 'revenue', 'contra_revenue')",
            name="ck_fin_accounts_type",
        ),
        CheckConstraint(
            "normal_balance IN ('debit', 'credit')",
            name="ck_fin_accounts_normal_balance",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
    )
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    account_type: Mapped[str] = mapped_column(String(24), nullable=False)
    normal_balance: Mapped[str] = mapped_column(String(10), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class FinancialJournalEntry(Base):
    """Append-only balanced double-entry journal header (immutable via PostgreSQL trigger)."""

    __tablename__ = "financial_journal_entries"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_fin_entries_tenant_id_id"),
        UniqueConstraint("tenant_id", "entry_number", name="uq_fin_entries_tenant_number"),
        ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["rental_orders.tenant_id", "rental_orders.id"],
            name="fk_fin_entries_tenant_order",
            ondelete="RESTRICT",
        ),
        CheckConstraint("currency = 'VND'", name="ck_fin_entries_currency_vnd"),
        CheckConstraint("total_debit_vnd > 0", name="ck_fin_entries_pos_debit"),
        CheckConstraint("total_credit_vnd > 0", name="ck_fin_entries_pos_credit"),
        CheckConstraint("total_debit_vnd = total_credit_vnd", name="ck_fin_entries_balanced"),
        Index(
            "ix_fin_entries_tenant_order_posted",
            "tenant_id",
            "order_id",
            "posted_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
    )
    order_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    entry_number: Mapped[str] = mapped_column(String(80), nullable=False)
    operation_type: Mapped[str] = mapped_column(String(64), nullable=False)
    business_reference: Mapped[str] = mapped_column(String(200), nullable=False)
    verification_status: Mapped[str] = mapped_column(String(40), nullable=False)
    currency: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
        default="VND",
        server_default=text("'VND'"),
    )
    total_debit_vnd: Mapped[int] = mapped_column(BigInteger, nullable=False)
    total_credit_vnd: Mapped[int] = mapped_column(BigInteger, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    posted_by_user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    posted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class FinancialJournalLine(Base):
    """Append-only double-entry journal line in exact integer VND."""

    __tablename__ = "financial_journal_lines"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "journal_entry_id",
            "line_index",
            name="uq_fin_lines_entry_line_index",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "journal_entry_id"],
            ["financial_journal_entries.tenant_id", "financial_journal_entries.id"],
            name="fk_fin_lines_tenant_entry",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "account_id"],
            ["financial_accounts.tenant_id", "financial_accounts.id"],
            name="fk_fin_lines_tenant_account",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["rental_orders.tenant_id", "rental_orders.id"],
            name="fk_fin_lines_tenant_order",
            ondelete="RESTRICT",
        ),
        CheckConstraint("line_index >= 1", name="ck_fin_lines_line_index"),
        CheckConstraint("direction IN ('debit', 'credit')", name="ck_fin_lines_direction"),
        CheckConstraint("amount_vnd > 0", name="ck_fin_lines_positive_amount"),
        Index(
            "ix_fin_lines_tenant_order_category",
            "tenant_id",
            "order_id",
            "financial_category",
        ),
        Index("ix_fin_lines_tenant_entry", "tenant_id", "journal_entry_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    journal_entry_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    order_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    line_index: Mapped[int] = mapped_column(Integer, nullable=False)
    direction: Mapped[str] = mapped_column(String(10), nullable=False)
    amount_vnd: Mapped[int] = mapped_column(BigInteger, nullable=False)
    financial_category: Mapped[str] = mapped_column(String(40), nullable=False)
    memo: Mapped[str | None] = mapped_column(Text, nullable=True)


class FinancialReversal(Base):
    """Immutable reversal mapping preventing double reversals at database level."""

    __tablename__ = "financial_reversals"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "original_entry_id",
            name="uq_fin_reversals_one_per_original",
        ),
        UniqueConstraint(
            "tenant_id",
            "reversal_entry_id",
            name="uq_fin_reversals_one_per_reversal",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "original_entry_id"],
            ["financial_journal_entries.tenant_id", "financial_journal_entries.id"],
            name="fk_fin_reversals_tenant_original",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "reversal_entry_id"],
            ["financial_journal_entries.tenant_id", "financial_journal_entries.id"],
            name="fk_fin_reversals_tenant_reversal",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "original_entry_id <> reversal_entry_id",
            name="ck_fin_reversals_distinct_entries",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    original_entry_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    reversal_entry_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    actor_user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class FinancialIdempotencyRecord(Base):
    """Recoverable idempotency ledger scoped to (tenant_id, operation, idempotency_key)."""

    __tablename__ = "financial_idempotency_records"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "operation",
            "idempotency_key",
            name="uq_fin_idem_tenant_op_key",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "result_entry_id"],
            ["financial_journal_entries.tenant_id", "financial_journal_entries.id"],
            name="fk_fin_idem_tenant_result_entry",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "status IN ('processing', 'completed', 'failed')",
            name="ck_fin_idem_status",
        ),
        Index(
            "ix_fin_idem_tenant_status_expires",
            "tenant_id",
            "status",
            "expires_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
    )
    operation: Mapped[str] = mapped_column(String(64), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=FinancialIdempotencyStatus.PROCESSING.value,
        server_default=text("'processing'"),
    )
    result_entry_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    response_status_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    response_body_json: Mapped[dict[str, object] | None] = mapped_column(JSONB, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    actor_user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class FinancialManualReceipt(Base):
    """Manual cash/bank-transfer receipt record (explicitly unverified externally)."""

    __tablename__ = "financial_manual_receipts"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_fin_receipts_tenant_id_id"),
        UniqueConstraint("tenant_id", "journal_entry_id", name="uq_fin_receipts_tenant_entry"),
        ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["rental_orders.tenant_id", "rental_orders.id"],
            name="fk_fin_receipts_tenant_order",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "journal_entry_id"],
            ["financial_journal_entries.tenant_id", "financial_journal_entries.id"],
            name="fk_fin_receipts_tenant_entry",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "category IN ('reservation_deposit', 'rental_prepayment', 'security_deposit')",
            name="ck_fin_receipts_category",
        ),
        CheckConstraint("amount_vnd > 0", name="ck_fin_receipts_pos_amount"),
        CheckConstraint(
            "payment_method IN ('cash', 'bank_transfer')",
            name="ck_fin_receipts_payment_method",
        ),
        CheckConstraint(
            "verification_status = 'manually_recorded_unverified'",
            name="ck_fin_receipts_unverified_only",
        ),
        Index("ix_fin_receipts_tenant_order", "tenant_id", "order_id", "recorded_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    order_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    journal_entry_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    amount_vnd: Mapped[int] = mapped_column(BigInteger, nullable=False)
    payment_method: Mapped[str] = mapped_column(String(20), nullable=False)
    evidence_reference: Mapped[str | None] = mapped_column(String(500), nullable=True)
    verification_status: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
        default=PaymentVerificationStatus.MANUALLY_RECORDED_UNVERIFIED.value,
        server_default=text("'manually_recorded_unverified'"),
    )
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    recorded_by_user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class FinancialRefundRequest(Base):
    """Multi-step refund workflow: requested -> approved/rejected -> recorded_as_refunded."""

    __tablename__ = "financial_refund_requests"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_fin_refunds_tenant_id_id"),
        ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["rental_orders.tenant_id", "rental_orders.id"],
            name="fk_fin_refunds_tenant_order",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "journal_entry_id"],
            ["financial_journal_entries.tenant_id", "financial_journal_entries.id"],
            name="fk_fin_refunds_tenant_entry",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "deposit_category IN ('reservation_deposit', 'rental_prepayment', 'security_deposit')",
            name="ck_fin_refunds_category",
        ),
        CheckConstraint("amount_vnd > 0", name="ck_fin_refunds_pos_amount"),
        CheckConstraint(
            "status IN ('requested', 'approved', 'rejected', 'recorded_as_refunded')",
            name="ck_fin_refunds_status",
        ),
        CheckConstraint(
            "payment_method IS NULL OR payment_method IN ('cash', 'bank_transfer')",
            name="ck_fin_refunds_payment_method",
        ),
        Index(
            "uq_fin_refunds_tenant_entry",
            "tenant_id",
            "journal_entry_id",
            unique=True,
            postgresql_where=text("journal_entry_id IS NOT NULL"),
        ),
        Index("ix_fin_refunds_tenant_order_status", "tenant_id", "order_id", "status"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    order_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    deposit_category: Mapped[str] = mapped_column(String(40), nullable=False)
    amount_vnd: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default=RefundRequestStatus.REQUESTED.value,
        server_default=text("'requested'"),
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    requested_by_user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    requested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    decided_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decision_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    recorded_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    recorded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    payment_method: Mapped[str | None] = mapped_column(String(20), nullable=True)
    evidence_reference: Mapped[str | None] = mapped_column(String(500), nullable=True)
    journal_entry_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class FinancialProposedCharge(Base):
    """Manual damage or late-return charge proposal requiring explicit authorized decision."""

    __tablename__ = "financial_proposed_charges"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_fin_charges_tenant_id_id"),
        ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["rental_orders.tenant_id", "rental_orders.id"],
            name="fk_fin_charges_tenant_order",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "incident_id"],
            ["rental_incidents.tenant_id", "rental_incidents.id"],
            name="fk_fin_charges_tenant_incident",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "journal_entry_id"],
            ["financial_journal_entries.tenant_id", "financial_journal_entries.id"],
            name="fk_fin_charges_tenant_entry",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "charge_type IN ('damage_charge', 'late_charge')",
            name="ck_fin_charges_type",
        ),
        CheckConstraint("amount_vnd > 0", name="ck_fin_charges_pos_amount"),
        CheckConstraint(
            "status IN ('proposed', 'approved', 'rejected')",
            name="ck_fin_charges_status",
        ),
        Index(
            "uq_fin_charges_tenant_entry",
            "tenant_id",
            "journal_entry_id",
            unique=True,
            postgresql_where=text("journal_entry_id IS NOT NULL"),
        ),
        Index("ix_fin_charges_tenant_order_status", "tenant_id", "order_id", "status"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    order_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    incident_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    charge_type: Mapped[str] = mapped_column(String(30), nullable=False)
    amount_vnd: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=ProposedChargeStatus.PROPOSED.value,
        server_default=text("'proposed'"),
    )
    description: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_reference: Mapped[str | None] = mapped_column(String(500), nullable=True)
    proposed_by_user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    proposed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    decided_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decision_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    journal_entry_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
