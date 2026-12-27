from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import (
    FinancialObligationExceededError,
    InvalidStateTransitionError,
    ResourceNotFoundError,
    SelfApprovalNotAllowedError,
    SettlementBlockedError,
)
from app.modules.finance.ledger_schemas import FinancialJournalEntryResponse
from app.modules.finance.ledger_service import (
    BalancedLineSpec,
    _build_entry_response,
    compute_request_fingerprint,
    execute_idempotent_operation,
    list_journal_entries,
    post_journal_entry_in_tx,
)
from app.modules.finance.models import (
    AllocationSourceCategory,
    FinancialAccount,
    FinancialAccountCode,
    FinancialCategory,
    FinancialJournalEntry,
    FinancialJournalLine,
    FinancialManualReceipt,
    FinancialProposedCharge,
    FinancialRefundRequest,
    FinancialReversal,
    LedgerDirection,
    LedgerOperationType,
    ManualReceiptCategory,
    PaymentMethod,
    PaymentVerificationStatus,
    ProposedChargeStatus,
    ProposedChargeType,
    RefundRequestStatus,
)
from app.modules.finance.settlement_schemas import (
    AllocateLiabilityToOrderInput,
    CreateRefundRequestInput,
    DecideProposedChargeInput,
    DecideRefundRequestInput,
    ManualReceiptResponse,
    OrderFinancialSummaryResponse,
    ProposeChargeInput,
    ProposedChargeResponse,
    RecordManualReceiptRequest,
    RecordRefundDisbursementInput,
    RefundRequestResponse,
)
from app.modules.rental.models import (
    FinancialSettlementStatus,
    IncidentStatus,
    RentalIncident,
    RentalOrder,
    RentalOrderQuote,
    RentalOrderStatus,
)
from app.modules.tenancy.context import TenantContext

_RECEIPT_ALLOWED_ORDER_STATUSES = frozenset(
    {
        RentalOrderStatus.CONFIRMED.value,
        RentalOrderStatus.CHECKED_OUT.value,
        RentalOrderStatus.PARTIALLY_RETURNED.value,
        RentalOrderStatus.RETURNED.value,
    }
)

_CATEGORY_TO_LIABILITY_ACCOUNT: dict[ManualReceiptCategory, FinancialAccountCode] = {
    ManualReceiptCategory.RESERVATION_DEPOSIT: FinancialAccountCode.LIABILITY_RESERVATION_DEPOSIT,
    ManualReceiptCategory.RENTAL_PREPAYMENT: FinancialAccountCode.LIABILITY_RENTAL_PREPAYMENT,
    ManualReceiptCategory.SECURITY_DEPOSIT: FinancialAccountCode.LIABILITY_SECURITY_DEPOSIT,
}

_CATEGORY_TO_RECEIPT_OP: dict[ManualReceiptCategory, LedgerOperationType] = {
    ManualReceiptCategory.RESERVATION_DEPOSIT: (
        LedgerOperationType.RECORD_RESERVATION_DEPOSIT_RECEIPT
    ),
    ManualReceiptCategory.RENTAL_PREPAYMENT: LedgerOperationType.RECORD_RENTAL_PREPAYMENT_RECEIPT,
    ManualReceiptCategory.SECURITY_DEPOSIT: LedgerOperationType.RECORD_SECURITY_DEPOSIT_RECEIPT,
}

_CATEGORY_TO_FINANCIAL_CATEGORY: dict[ManualReceiptCategory, FinancialCategory] = {
    ManualReceiptCategory.RESERVATION_DEPOSIT: FinancialCategory.RESERVATION_DEPOSIT,
    ManualReceiptCategory.RENTAL_PREPAYMENT: FinancialCategory.RENTAL_PREPAYMENT,
    ManualReceiptCategory.SECURITY_DEPOSIT: FinancialCategory.SECURITY_DEPOSIT,
}


@dataclass(frozen=True, slots=True)
class _ComputedOrderTotals:
    rental_charge_due_vnd: int
    posted_rental_charge_vnd: int
    reservation_deposit_due_vnd: int
    rental_prepayment_due_vnd: int
    security_deposit_due_vnd: int
    approved_damage_charges_vnd: int
    approved_late_charges_vnd: int
    reservation_deposit_received_vnd: int
    rental_prepayment_received_vnd: int
    security_deposit_received_vnd: int
    reservation_deposit_refunded_vnd: int
    rental_prepayment_refunded_vnd: int
    security_deposit_refunded_vnd: int
    reservation_deposit_allocated_vnd: int
    rental_prepayment_applied_vnd: int
    pending_refund_requests_count: int
    pending_proposed_charges_count: int
    open_incidents_count: int
    reversed_entry_ids: frozenset[UUID]

    @property
    def total_recorded_received_vnd(self) -> int:
        return (
            self.reservation_deposit_received_vnd
            + self.rental_prepayment_received_vnd
            + self.security_deposit_received_vnd
        )

    @property
    def total_recorded_refunded_vnd(self) -> int:
        return (
            self.reservation_deposit_refunded_vnd
            + self.rental_prepayment_refunded_vnd
            + self.security_deposit_refunded_vnd
        )

    @property
    def total_allocated_to_ar_vnd(self) -> int:
        return self.reservation_deposit_allocated_vnd + self.rental_prepayment_applied_vnd

    @property
    def reservation_deposit_refundable_vnd(self) -> int:
        return max(
            0,
            self.reservation_deposit_received_vnd
            - self.reservation_deposit_refunded_vnd
            - self.reservation_deposit_allocated_vnd,
        )

    @property
    def rental_prepayment_refundable_vnd(self) -> int:
        return max(
            0,
            self.rental_prepayment_received_vnd
            - self.rental_prepayment_refunded_vnd
            - self.rental_prepayment_applied_vnd,
        )

    @property
    def security_deposit_refundable_vnd(self) -> int:
        return max(0, self.security_deposit_received_vnd - self.security_deposit_refunded_vnd)

    @property
    def total_refundable_vnd(self) -> int:
        return (
            self.reservation_deposit_refundable_vnd
            + self.rental_prepayment_refundable_vnd
            + self.security_deposit_refundable_vnd
        )

    @property
    def total_rental_and_charge_obligations_vnd(self) -> int:
        return (
            self.rental_charge_due_vnd
            + self.approved_damage_charges_vnd
            + self.approved_late_charges_vnd
        )

    @property
    def outstanding_rental_obligation_vnd(self) -> int:
        """Unsettled rental/charge AR (ONLY explicit allocations reduce AR; never silent)."""
        return max(
            0,
            self.total_rental_and_charge_obligations_vnd - self.total_allocated_to_ar_vnd,
        )

    @property
    def uncollected_rental_receipt_cap_vnd(self) -> int:
        """Remaining rental & charge amount that may be collected via manual receipts."""
        net_collected = (
            max(0, self.reservation_deposit_received_vnd - self.reservation_deposit_refunded_vnd)
            + max(0, self.rental_prepayment_received_vnd - self.rental_prepayment_refunded_vnd)
        )
        return max(0, self.total_rental_and_charge_obligations_vnd - net_collected)

    def refundable_for_category(self, category: ManualReceiptCategory) -> int:
        if category == ManualReceiptCategory.RESERVATION_DEPOSIT:
            return self.reservation_deposit_refundable_vnd
        if category == ManualReceiptCategory.RENTAL_PREPAYMENT:
            return self.rental_prepayment_refundable_vnd
        return self.security_deposit_refundable_vnd


def _clearing_account_for_method(method: PaymentMethod) -> FinancialAccountCode:
    if method == PaymentMethod.CASH:
        return FinancialAccountCode.CASH_CLEARING
    return FinancialAccountCode.BANK_TRANSFER_CLEARING


def _lock_order(db: Session, tenant_id: UUID, order_id: UUID) -> RentalOrder:
    order = db.scalar(
        select(RentalOrder)
        .where(RentalOrder.tenant_id == tenant_id, RentalOrder.id == order_id)
        .with_for_update()
    )
    if order is None:
        raise ResourceNotFoundError("Rental order was not found for the current tenant.")
    return order


def _compute_order_totals(
    db: Session,
    tenant_id: UUID,
    order: RentalOrder,
) -> _ComputedOrderTotals:
    quote: RentalOrderQuote | None = None
    if order.confirmed_quote_id is not None:
        quote = db.scalar(
            select(RentalOrderQuote).where(
                RentalOrderQuote.tenant_id == tenant_id,
                RentalOrderQuote.id == order.confirmed_quote_id,
            )
        )

    reversed_entry_ids = frozenset(
        db.scalars(
            select(FinancialReversal.original_entry_id).where(
                FinancialReversal.tenant_id == tenant_id
            )
        ).all()
    )

    # Active (unreversed, non-reversal) journal entries for this order
    entries = list(
        db.scalars(
            select(FinancialJournalEntry).where(
                FinancialJournalEntry.tenant_id == tenant_id,
                FinancialJournalEntry.order_id == order.id,
            )
        ).all()
    )
    active_entries = [
        e
        for e in entries
        if e.id not in reversed_entry_ids
        and e.operation_type != LedgerOperationType.POST_REVERSAL.value
    ]
    active_entry_ids = {e.id for e in active_entries}

    posted_rental_charge = 0
    approved_damage = 0
    approved_late = 0
    res_dep_rec = 0
    prep_rec = 0
    sec_dep_rec = 0
    res_dep_ref = 0
    prep_ref = 0
    sec_dep_ref = 0
    res_dep_alloc = 0
    prep_applied = 0

    for e in active_entries:
        if e.operation_type == LedgerOperationType.POST_RENTAL_CHARGE.value:
            posted_rental_charge += e.total_debit_vnd
        elif e.operation_type == LedgerOperationType.POST_APPROVED_DAMAGE_CHARGE.value:
            approved_damage += e.total_debit_vnd
        elif e.operation_type == LedgerOperationType.POST_APPROVED_LATE_CHARGE.value:
            approved_late += e.total_debit_vnd
        elif e.operation_type == LedgerOperationType.RECORD_RESERVATION_DEPOSIT_RECEIPT.value:
            res_dep_rec += e.total_debit_vnd
        elif e.operation_type == LedgerOperationType.RECORD_RENTAL_PREPAYMENT_RECEIPT.value:
            prep_rec += e.total_debit_vnd
        elif e.operation_type == LedgerOperationType.RECORD_SECURITY_DEPOSIT_RECEIPT.value:
            sec_dep_rec += e.total_debit_vnd
        elif e.operation_type == LedgerOperationType.ALLOCATE_RESERVATION_DEPOSIT.value:
            res_dep_alloc += e.total_debit_vnd
        elif e.operation_type == LedgerOperationType.APPLY_RENTAL_PREPAYMENT.value:
            prep_applied += e.total_debit_vnd

    # Map active refund entries by which liability account was debited
    refund_entry_ids = [
        e.id
        for e in active_entries
        if e.operation_type == LedgerOperationType.RECORD_REFUND.value
        and e.id in active_entry_ids
    ]
    if refund_entry_ids:
        refund_rows = db.execute(
            select(FinancialAccount.code, FinancialJournalLine.amount_vnd)
            .join(
                FinancialAccount,
                (FinancialAccount.tenant_id == FinancialJournalLine.tenant_id)
                & (FinancialAccount.id == FinancialJournalLine.account_id),
            )
            .where(
                FinancialJournalLine.tenant_id == tenant_id,
                FinancialJournalLine.journal_entry_id.in_(refund_entry_ids),
                FinancialJournalLine.direction == LedgerDirection.DEBIT.value,
            )
        ).all()
        for acc_code, amount_vnd in refund_rows:
            amt = int(amount_vnd)
            if acc_code == FinancialAccountCode.LIABILITY_RESERVATION_DEPOSIT.value:
                res_dep_ref += amt
            elif acc_code == FinancialAccountCode.LIABILITY_RENTAL_PREPAYMENT.value:
                prep_ref += amt
            elif acc_code == FinancialAccountCode.LIABILITY_SECURITY_DEPOSIT.value:
                sec_dep_ref += amt

    pending_refunds = int(
        db.scalar(
            select(func.count(FinancialRefundRequest.id)).where(
                FinancialRefundRequest.tenant_id == tenant_id,
                FinancialRefundRequest.order_id == order.id,
                FinancialRefundRequest.status.in_(
                    (RefundRequestStatus.REQUESTED.value, RefundRequestStatus.APPROVED.value)
                ),
            )
        )
        or 0
    )
    pending_charges = int(
        db.scalar(
            select(func.count(FinancialProposedCharge.id)).where(
                FinancialProposedCharge.tenant_id == tenant_id,
                FinancialProposedCharge.order_id == order.id,
                FinancialProposedCharge.status == ProposedChargeStatus.PROPOSED.value,
            )
        )
        or 0
    )
    open_incidents = int(
        db.scalar(
            select(func.count(RentalIncident.id)).where(
                RentalIncident.tenant_id == tenant_id,
                RentalIncident.order_id == order.id,
                RentalIncident.status == IncidentStatus.OPEN.value,
            )
        )
        or 0
    )

    rental_charge_due = quote.rental_charge_vnd if quote is not None else posted_rental_charge
    res_dep_due = quote.reservation_deposit_vnd if quote is not None else 0
    prep_due = quote.rental_prepayment_vnd if quote is not None else 0
    sec_dep_due = quote.refundable_security_deposit_vnd if quote is not None else 0

    return _ComputedOrderTotals(
        rental_charge_due_vnd=rental_charge_due,
        posted_rental_charge_vnd=posted_rental_charge,
        reservation_deposit_due_vnd=res_dep_due,
        rental_prepayment_due_vnd=prep_due,
        security_deposit_due_vnd=sec_dep_due,
        approved_damage_charges_vnd=approved_damage,
        approved_late_charges_vnd=approved_late,
        reservation_deposit_received_vnd=res_dep_rec,
        rental_prepayment_received_vnd=prep_rec,
        security_deposit_received_vnd=sec_dep_rec,
        reservation_deposit_refunded_vnd=res_dep_ref,
        rental_prepayment_refunded_vnd=prep_ref,
        security_deposit_refunded_vnd=sec_dep_ref,
        reservation_deposit_allocated_vnd=res_dep_alloc,
        rental_prepayment_applied_vnd=prep_applied,
        pending_refund_requests_count=pending_refunds,
        pending_proposed_charges_count=pending_charges,
        open_incidents_count=open_incidents,
        reversed_entry_ids=reversed_entry_ids,
    )


def _compute_settlement_blockers(
    order: RentalOrder,
    totals: _ComputedOrderTotals,
) -> list[str]:
    blockers: list[str] = []
    if order.status not in (RentalOrderStatus.RETURNED.value, RentalOrderStatus.CANCELLED.value):
        blockers.append(
            f"Order operational status is '{order.status}'; must be 'returned' or 'cancelled' "
            "before financial settlement."
        )
    if totals.pending_refund_requests_count > 0:
        blockers.append(
            f"{totals.pending_refund_requests_count} refund request(s) are still pending "
            "approval or refund recording."
        )
    if totals.pending_proposed_charges_count > 0:
        blockers.append(
            f"{totals.pending_proposed_charges_count} proposed damage/late charge(s) await "
            "authorized decision."
        )
    if totals.open_incidents_count > 0:
        blockers.append(
            f"{totals.open_incidents_count} operational incident(s) on this order remain open."
        )
    if (
        order.status == RentalOrderStatus.RETURNED.value
        and totals.outstanding_rental_obligation_vnd > 0
    ):
        blockers.append(
            f"Outstanding rental/charge obligation of "
            f"{totals.outstanding_rental_obligation_vnd:,} VND remains unallocated/unpaid."
        )
    if totals.reservation_deposit_refundable_vnd > 0:
        blockers.append(
            f"Unresolved reservation deposit of {totals.reservation_deposit_refundable_vnd:,} VND "
            "must be explicitly allocated to rental AR or refunded (never silently converted)."
        )
    if totals.rental_prepayment_refundable_vnd > 0:
        blockers.append(
            f"Unapplied rental prepayment of {totals.rental_prepayment_refundable_vnd:,} VND "
            "must be explicitly applied against rental AR or refunded."
        )
    if totals.security_deposit_refundable_vnd > 0:
        blockers.append(
            f"Refundable security deposit of {totals.security_deposit_refundable_vnd:,} VND "
            "has not yet been recorded as refunded."
        )
    return blockers


def _committed_pending_refund_amount(
    db: Session,
    tenant_id: UUID,
    order_id: UUID,
    category: ManualReceiptCategory,
    *,
    exclude_request_id: UUID | None = None,
) -> int:
    filters = [
        FinancialRefundRequest.tenant_id == tenant_id,
        FinancialRefundRequest.order_id == order_id,
        FinancialRefundRequest.deposit_category == category.value,
        FinancialRefundRequest.status.in_(
            (RefundRequestStatus.REQUESTED.value, RefundRequestStatus.APPROVED.value)
        ),
    ]
    if exclude_request_id is not None:
        filters.append(FinancialRefundRequest.id != exclude_request_id)
    return int(
        db.scalar(
            select(func.coalesce(func.sum(FinancialRefundRequest.amount_vnd), 0)).where(*filters)
        )
        or 0
    )


def get_order_financial_summary(
    db: Session,
    ctx: TenantContext,
    *,
    order_id: UUID,
    settings: Settings,
) -> OrderFinancialSummaryResponse:
    order = db.scalar(
        select(RentalOrder).where(
            RentalOrder.tenant_id == ctx.tenant_id,
            RentalOrder.id == order_id,
        )
    )
    if order is None:
        raise ResourceNotFoundError("Rental order was not found for the current tenant.")

    totals = _compute_order_totals(db, ctx.tenant_id, order)
    blockers = _compute_settlement_blockers(order, totals)

    receipts_rows = list(
        db.scalars(
            select(FinancialManualReceipt)
            .where(
                FinancialManualReceipt.tenant_id == ctx.tenant_id,
                FinancialManualReceipt.order_id == order.id,
            )
            .order_by(FinancialManualReceipt.recorded_at.desc())
        ).all()
    )
    receipts = [
        ManualReceiptResponse(
            id=r.id,
            tenant_id=r.tenant_id,
            order_id=r.order_id,
            journal_entry_id=r.journal_entry_id,
            category=ManualReceiptCategory(r.category),
            amount_vnd=r.amount_vnd,
            payment_method=PaymentMethod(r.payment_method),
            evidence_reference=r.evidence_reference,
            verification_status=PaymentVerificationStatus(r.verification_status),
            idempotency_key=r.idempotency_key,
            notes=r.notes,
            recorded_by_user_id=r.recorded_by_user_id,
            recorded_at=r.recorded_at,
            is_reversed=r.journal_entry_id in totals.reversed_entry_ids,
        )
        for r in receipts_rows
    ]

    refunds_rows = list(
        db.scalars(
            select(FinancialRefundRequest)
            .where(
                FinancialRefundRequest.tenant_id == ctx.tenant_id,
                FinancialRefundRequest.order_id == order.id,
            )
            .order_by(FinancialRefundRequest.requested_at.desc())
        ).all()
    )
    refunds = [RefundRequestResponse.model_validate(rr) for rr in refunds_rows]

    charges_rows = list(
        db.scalars(
            select(FinancialProposedCharge)
            .where(
                FinancialProposedCharge.tenant_id == ctx.tenant_id,
                FinancialProposedCharge.order_id == order.id,
            )
            .order_by(FinancialProposedCharge.proposed_at.desc())
        ).all()
    )
    charges = [ProposedChargeResponse.model_validate(ch) for ch in charges_rows]

    movements, _ = list_journal_entries(db, ctx, order_id=order.id, limit=200, offset=0)

    return OrderFinancialSummaryResponse(
        order_id=order.id,
        order_code=order.order_code,
        order_operational_status=order.status,
        financial_settlement_status=order.financial_settlement_status,
        sandbox_finance_enabled=settings.is_finance_sandbox_allowed,
        external_payment_verification_supported=False,
        rental_charge_due_vnd=totals.rental_charge_due_vnd,
        reservation_deposit_due_vnd=totals.reservation_deposit_due_vnd,
        rental_prepayment_due_vnd=totals.rental_prepayment_due_vnd,
        security_deposit_due_vnd=totals.security_deposit_due_vnd,
        approved_damage_charges_vnd=totals.approved_damage_charges_vnd,
        approved_late_charges_vnd=totals.approved_late_charges_vnd,
        reservation_deposit_received_vnd=totals.reservation_deposit_received_vnd,
        rental_prepayment_received_vnd=totals.rental_prepayment_received_vnd,
        security_deposit_received_vnd=totals.security_deposit_received_vnd,
        total_recorded_received_vnd=totals.total_recorded_received_vnd,
        reservation_deposit_refunded_vnd=totals.reservation_deposit_refunded_vnd,
        rental_prepayment_refunded_vnd=totals.rental_prepayment_refunded_vnd,
        security_deposit_refunded_vnd=totals.security_deposit_refunded_vnd,
        total_recorded_refunded_vnd=totals.total_recorded_refunded_vnd,
        reservation_deposit_allocated_vnd=totals.reservation_deposit_allocated_vnd,
        rental_prepayment_applied_vnd=totals.rental_prepayment_applied_vnd,
        total_allocated_to_ar_vnd=totals.total_allocated_to_ar_vnd,
        reservation_deposit_refundable_vnd=totals.reservation_deposit_refundable_vnd,
        rental_prepayment_refundable_vnd=totals.rental_prepayment_refundable_vnd,
        security_deposit_refundable_vnd=totals.security_deposit_refundable_vnd,
        total_refundable_vnd=totals.total_refundable_vnd,
        outstanding_rental_obligation_vnd=totals.outstanding_rental_obligation_vnd,
        pending_refund_requests_count=totals.pending_refund_requests_count,
        pending_proposed_charges_count=totals.pending_proposed_charges_count,
        open_incidents_count=totals.open_incidents_count,
        can_settle=len(blockers) == 0
        and order.financial_settlement_status == FinancialSettlementStatus.PENDING_SETTLEMENT.value,
        settlement_blockers=blockers,
        receipts=receipts,
        refund_requests=refunds,
        proposed_charges=charges,
        movements=movements,
    )


def record_manual_receipt(
    db: Session,
    ctx: TenantContext,
    *,
    order_id: UUID,
    payload: RecordManualReceiptRequest,
    idempotency_key: str,
) -> ManualReceiptResponse:
    fingerprint = compute_request_fingerprint(
        {
            "order_id": str(order_id),
            "category": payload.category.value,
            "amount_vnd": payload.amount_vnd,
            "payment_method": payload.payment_method.value,
            "evidence_reference": payload.evidence_reference,
            "notes": payload.notes,
        }
    )

    def _run() -> tuple[UUID | None, dict[str, Any]]:
        order = _lock_order(db, ctx.tenant_id, order_id)
        if order.status not in _RECEIPT_ALLOWED_ORDER_STATUSES:
            raise InvalidStateTransitionError(
                f"Cannot record manual receipt while order status is '{order.status}'."
            )
        if order.financial_settlement_status == FinancialSettlementStatus.SETTLED.value:
            raise InvalidStateTransitionError(
                "Order is already financially settled; cannot record new receipts."
            )

        totals = _compute_order_totals(db, ctx.tenant_id, order)

        # Enforce overpayment protection under the order row lock when a confirmed quote exists.
        if order.confirmed_quote_id is not None:
            if payload.category == ManualReceiptCategory.RESERVATION_DEPOSIT:
                if totals.reservation_deposit_due_vnd <= 0:
                    raise FinancialObligationExceededError(
                        "Order quote does not require a reservation deposit."
                    )
                net_res_dep = max(
                    0,
                    totals.reservation_deposit_received_vnd
                    - totals.reservation_deposit_refunded_vnd,
                )
                if net_res_dep + payload.amount_vnd > totals.reservation_deposit_due_vnd:
                    raise FinancialObligationExceededError(
                        "Receipt would exceed the quoted reservation deposit obligation."
                    )
            elif payload.category == ManualReceiptCategory.SECURITY_DEPOSIT:
                if totals.security_deposit_due_vnd <= 0:
                    raise FinancialObligationExceededError(
                        "Order quote does not require a refundable security deposit."
                    )
                if (
                    totals.security_deposit_refundable_vnd + payload.amount_vnd
                    > totals.security_deposit_due_vnd
                ):
                    raise FinancialObligationExceededError(
                        "Receipt would exceed the quoted refundable security deposit obligation."
                    )
            elif (
                payload.category == ManualReceiptCategory.RENTAL_PREPAYMENT
                and payload.amount_vnd > totals.uncollected_rental_receipt_cap_vnd
            ):
                raise FinancialObligationExceededError(
                    "Receipt would exceed the uncollected rental and approved charge obligation."
                )

        clearing_acc = _clearing_account_for_method(payload.payment_method)
        liability_acc = _CATEGORY_TO_LIABILITY_ACCOUNT[payload.category]
        fin_cat = _CATEGORY_TO_FINANCIAL_CATEGORY[payload.category]
        op_type = _CATEGORY_TO_RECEIPT_OP[payload.category]

        entry = post_journal_entry_in_tx(
            db,
            ctx,
            order_id=order.id,
            operation_type=op_type,
            business_reference=f"{order.order_code}:{payload.category.value}",
            verification_status=PaymentVerificationStatus.MANUALLY_RECORDED_UNVERIFIED,
            description=(
                f"Manual {payload.payment_method.value} receipt ({payload.category.value}) "
                f"for {order.order_code} [unverified external]"
            ),
            lines=[
                BalancedLineSpec(
                    account_code=clearing_acc,
                    direction=LedgerDirection.DEBIT,
                    amount_vnd=payload.amount_vnd,
                    financial_category=fin_cat,
                    memo=payload.evidence_reference,
                ),
                BalancedLineSpec(
                    account_code=liability_acc,
                    direction=LedgerDirection.CREDIT,
                    amount_vnd=payload.amount_vnd,
                    financial_category=fin_cat,
                    memo=payload.notes,
                ),
            ],
            lock_order=False,
        )

        now = datetime.now(UTC)
        receipt = FinancialManualReceipt(
            id=uuid4(),
            tenant_id=ctx.tenant_id,
            order_id=order.id,
            journal_entry_id=entry.id,
            category=payload.category.value,
            amount_vnd=payload.amount_vnd,
            payment_method=payload.payment_method.value,
            evidence_reference=payload.evidence_reference,
            verification_status=PaymentVerificationStatus.MANUALLY_RECORDED_UNVERIFIED.value,
            idempotency_key=idempotency_key.strip(),
            notes=payload.notes,
            recorded_by_user_id=ctx.user_id,
            recorded_at=now,
        )
        db.add(receipt)
        db.flush()

        resp = ManualReceiptResponse(
            id=receipt.id,
            tenant_id=receipt.tenant_id,
            order_id=receipt.order_id,
            journal_entry_id=receipt.journal_entry_id,
            category=ManualReceiptCategory(receipt.category),
            amount_vnd=receipt.amount_vnd,
            payment_method=PaymentMethod(receipt.payment_method),
            evidence_reference=receipt.evidence_reference,
            verification_status=PaymentVerificationStatus(receipt.verification_status),
            idempotency_key=receipt.idempotency_key,
            notes=receipt.notes,
            recorded_by_user_id=receipt.recorded_by_user_id,
            recorded_at=receipt.recorded_at,
            is_reversed=False,
        )
        return entry.id, resp.model_dump(mode="json", by_alias=False)

    _, body = execute_idempotent_operation(
        db,
        ctx,
        operation=f"settlement.receipt.{order_id}",
        idempotency_key=idempotency_key,
        request_fingerprint=fingerprint,
        success_status_code=201,
        execute_fn=_run,
    )
    return ManualReceiptResponse.model_validate(body)


def create_refund_request(
    db: Session,
    ctx: TenantContext,
    *,
    order_id: UUID,
    payload: CreateRefundRequestInput,
    idempotency_key: str,
) -> RefundRequestResponse:
    fingerprint = compute_request_fingerprint(
        {
            "order_id": str(order_id),
            "deposit_category": payload.deposit_category.value,
            "amount_vnd": payload.amount_vnd,
            "reason": payload.reason,
        }
    )

    def _run() -> tuple[UUID | None, dict[str, Any]]:
        order = _lock_order(db, ctx.tenant_id, order_id)
        totals = _compute_order_totals(db, ctx.tenant_id, order)
        refundable = totals.refundable_for_category(payload.deposit_category)
        already_committed = _committed_pending_refund_amount(
            db, ctx.tenant_id, order.id, payload.deposit_category
        )
        available = refundable - already_committed
        if payload.amount_vnd > available:
            raise FinancialObligationExceededError(
                f"Refund request ({payload.amount_vnd:,} VND) exceeds available refundable "
                f"{payload.deposit_category.value} limit ({max(0, available):,} VND)."
            )

        now = datetime.now(UTC)
        req = FinancialRefundRequest(
            id=uuid4(),
            tenant_id=ctx.tenant_id,
            order_id=order.id,
            deposit_category=payload.deposit_category.value,
            amount_vnd=payload.amount_vnd,
            status=RefundRequestStatus.REQUESTED.value,
            reason=payload.reason,
            requested_by_user_id=ctx.user_id,
            requested_at=now,
            updated_at=now,
        )
        db.add(req)
        db.flush()
        resp = RefundRequestResponse.model_validate(req)
        return None, resp.model_dump(mode="json", by_alias=False)

    _, body = execute_idempotent_operation(
        db,
        ctx,
        operation=f"settlement.refund.request.{order_id}",
        idempotency_key=idempotency_key,
        request_fingerprint=fingerprint,
        success_status_code=201,
        execute_fn=_run,
    )
    return RefundRequestResponse.model_validate(body)


def approve_refund_request(
    db: Session,
    ctx: TenantContext,
    *,
    refund_request_id: UUID,
    payload: DecideRefundRequestInput,
    require_distinct_approver: bool,
) -> RefundRequestResponse:
    req = db.scalar(
        select(FinancialRefundRequest)
        .where(
            FinancialRefundRequest.tenant_id == ctx.tenant_id,
            FinancialRefundRequest.id == refund_request_id,
        )
        .with_for_update()
    )
    if req is None:
        raise ResourceNotFoundError("Refund request was not found for the current tenant.")

    order = _lock_order(db, ctx.tenant_id, req.order_id)

    if req.status != RefundRequestStatus.REQUESTED.value:
        raise InvalidStateTransitionError(
            f"Refund request is in status '{req.status}' and cannot be approved."
        )

    if require_distinct_approver and req.requested_by_user_id == ctx.user_id:
        raise SelfApprovalNotAllowedError()

    category = ManualReceiptCategory(req.deposit_category)
    totals = _compute_order_totals(db, ctx.tenant_id, order)
    refundable = totals.refundable_for_category(category)
    other_committed = _committed_pending_refund_amount(
        db,
        ctx.tenant_id,
        order.id,
        category,
        exclude_request_id=req.id,
    )
    if req.amount_vnd > refundable - other_committed:
        raise FinancialObligationExceededError(
            "Refund amount now exceeds remaining refundable obligation."
        )

    now = datetime.now(UTC)
    req.status = RefundRequestStatus.APPROVED.value
    req.decided_by_user_id = ctx.user_id
    req.decided_at = now
    req.decision_notes = payload.decision_notes
    req.updated_at = now
    db.commit()
    return RefundRequestResponse.model_validate(req)


def reject_refund_request(
    db: Session,
    ctx: TenantContext,
    *,
    refund_request_id: UUID,
    payload: DecideRefundRequestInput,
) -> RefundRequestResponse:
    req = db.scalar(
        select(FinancialRefundRequest)
        .where(
            FinancialRefundRequest.tenant_id == ctx.tenant_id,
            FinancialRefundRequest.id == refund_request_id,
        )
        .with_for_update()
    )
    if req is None:
        raise ResourceNotFoundError("Refund request was not found for the current tenant.")

    if req.status != RefundRequestStatus.REQUESTED.value:
        raise InvalidStateTransitionError(
            f"Refund request is in status '{req.status}' and cannot be rejected."
        )

    now = datetime.now(UTC)
    req.status = RefundRequestStatus.REJECTED.value
    req.decided_by_user_id = ctx.user_id
    req.decided_at = now
    req.decision_notes = payload.decision_notes
    req.updated_at = now
    db.commit()
    return RefundRequestResponse.model_validate(req)


def record_refund_disbursement(
    db: Session,
    ctx: TenantContext,
    *,
    refund_request_id: UUID,
    payload: RecordRefundDisbursementInput,
    idempotency_key: str,
) -> RefundRequestResponse:
    fingerprint = compute_request_fingerprint(
        {
            "refund_request_id": str(refund_request_id),
            "payment_method": payload.payment_method.value,
            "evidence_reference": payload.evidence_reference,
        }
    )

    def _run() -> tuple[UUID | None, dict[str, Any]]:
        req = db.scalar(
            select(FinancialRefundRequest)
            .where(
                FinancialRefundRequest.tenant_id == ctx.tenant_id,
                FinancialRefundRequest.id == refund_request_id,
            )
            .with_for_update()
        )
        if req is None:
            raise ResourceNotFoundError("Refund request was not found for the current tenant.")

        order = _lock_order(db, ctx.tenant_id, req.order_id)

        if req.status != RefundRequestStatus.APPROVED.value:
            raise InvalidStateTransitionError(
                f"Only an approved refund request can be recorded as refunded "
                f"(current status: '{req.status}')."
            )

        category = ManualReceiptCategory(req.deposit_category)
        totals = _compute_order_totals(db, ctx.tenant_id, order)
        refundable = totals.refundable_for_category(category)
        if req.amount_vnd > refundable:
            raise FinancialObligationExceededError(
                f"Cannot record refund of {req.amount_vnd:,} VND; remaining refundable "
                f"{category.value} is {refundable:,} VND."
            )

        liability_acc = _CATEGORY_TO_LIABILITY_ACCOUNT[category]
        clearing_acc = _clearing_account_for_method(payload.payment_method)
        entry = post_journal_entry_in_tx(
            db,
            ctx,
            order_id=order.id,
            operation_type=LedgerOperationType.RECORD_REFUND,
            business_reference=f"{order.order_code}:REFUND:{req.id.hex[:8]}",
            verification_status=PaymentVerificationStatus.MANUALLY_RECORDED_UNVERIFIED,
            description=(
                f"Manual {payload.payment_method.value} refund recorded for {order.order_code} "
                f"({category.value}) [unverified external]"
            ),
            lines=[
                BalancedLineSpec(
                    account_code=liability_acc,
                    direction=LedgerDirection.DEBIT,
                    amount_vnd=req.amount_vnd,
                    financial_category=FinancialCategory.REFUND,
                    memo=req.reason,
                ),
                BalancedLineSpec(
                    account_code=clearing_acc,
                    direction=LedgerDirection.CREDIT,
                    amount_vnd=req.amount_vnd,
                    financial_category=FinancialCategory.REFUND,
                    memo=payload.evidence_reference,
                ),
            ],
            lock_order=False,
        )

        now = datetime.now(UTC)
        req.status = RefundRequestStatus.RECORDED_AS_REFUNDED.value
        req.recorded_by_user_id = ctx.user_id
        req.recorded_at = now
        req.payment_method = payload.payment_method.value
        req.evidence_reference = payload.evidence_reference
        req.journal_entry_id = entry.id
        req.updated_at = now
        db.flush()

        resp = RefundRequestResponse.model_validate(req)
        return entry.id, resp.model_dump(mode="json", by_alias=False)

    _, body = execute_idempotent_operation(
        db,
        ctx,
        operation=f"settlement.refund.record.{refund_request_id}",
        idempotency_key=idempotency_key,
        request_fingerprint=fingerprint,
        success_status_code=200,
        execute_fn=_run,
    )
    return RefundRequestResponse.model_validate(body)


def propose_charge(
    db: Session,
    ctx: TenantContext,
    *,
    order_id: UUID,
    payload: ProposeChargeInput,
) -> ProposedChargeResponse:
    order = _lock_order(db, ctx.tenant_id, order_id)
    if order.status not in _RECEIPT_ALLOWED_ORDER_STATUSES:
        raise InvalidStateTransitionError(
            f"Cannot propose damage/late charge while order status is '{order.status}'."
        )
    if order.financial_settlement_status == FinancialSettlementStatus.SETTLED.value:
        raise InvalidStateTransitionError(
            "Order is already financially settled; cannot propose additional charges."
        )

    if payload.incident_id is not None:
        incident = db.scalar(
            select(RentalIncident).where(
                RentalIncident.tenant_id == ctx.tenant_id,
                RentalIncident.id == payload.incident_id,
            )
        )
        if incident is None:
            raise ResourceNotFoundError(
                "Operational incident was not found for the current tenant."
            )

    now = datetime.now(UTC)
    charge = FinancialProposedCharge(
        id=uuid4(),
        tenant_id=ctx.tenant_id,
        order_id=order.id,
        incident_id=payload.incident_id,
        charge_type=payload.charge_type.value,
        amount_vnd=payload.amount_vnd,
        status=ProposedChargeStatus.PROPOSED.value,
        description=payload.description,
        evidence_reference=payload.evidence_reference,
        proposed_by_user_id=ctx.user_id,
        proposed_at=now,
        updated_at=now,
    )
    db.add(charge)
    db.commit()
    return ProposedChargeResponse.model_validate(charge)


def decide_proposed_charge(
    db: Session,
    ctx: TenantContext,
    *,
    charge_id: UUID,
    payload: DecideProposedChargeInput,
    idempotency_key: str,
) -> ProposedChargeResponse:
    fingerprint = compute_request_fingerprint(
        {
            "charge_id": str(charge_id),
            "approve": payload.approve,
            "decision_notes": payload.decision_notes,
        }
    )

    def _run() -> tuple[UUID | None, dict[str, Any]]:
        charge = db.scalar(
            select(FinancialProposedCharge)
            .where(
                FinancialProposedCharge.tenant_id == ctx.tenant_id,
                FinancialProposedCharge.id == charge_id,
            )
            .with_for_update()
        )
        if charge is None:
            raise ResourceNotFoundError("Proposed charge was not found for the current tenant.")

        order = _lock_order(db, ctx.tenant_id, charge.order_id)

        if charge.status != ProposedChargeStatus.PROPOSED.value:
            raise InvalidStateTransitionError(
                f"Proposed charge is already '{charge.status}' and cannot be decided again."
            )

        now = datetime.now(UTC)
        entry_id: UUID | None = None

        if payload.approve:
            is_damage = charge.charge_type == ProposedChargeType.DAMAGE_CHARGE.value
            op_type = (
                LedgerOperationType.POST_APPROVED_DAMAGE_CHARGE
                if is_damage
                else LedgerOperationType.POST_APPROVED_LATE_CHARGE
            )
            revenue_acc = (
                FinancialAccountCode.REVENUE_DAMAGE_CHARGE
                if is_damage
                else FinancialAccountCode.REVENUE_LATE_CHARGE
            )
            fin_cat = (
                FinancialCategory.DAMAGE_CHARGE if is_damage else FinancialCategory.LATE_CHARGE
            )

            # Never automatically deduct from security deposit; posts distinct AR receivable.
            entry = post_journal_entry_in_tx(
                db,
                ctx,
                order_id=order.id,
                operation_type=op_type,
                business_reference=f"{order.order_code}:{charge.charge_type}:{charge.id.hex[:8]}",
                verification_status=PaymentVerificationStatus.INTERNAL_OBLIGATION,
                description=f"Approved {charge.charge_type} for {order.order_code}: "
                f"{charge.description}",
                lines=[
                    BalancedLineSpec(
                        account_code=FinancialAccountCode.AR_RENTAL_RECEIVABLE,
                        direction=LedgerDirection.DEBIT,
                        amount_vnd=charge.amount_vnd,
                        financial_category=fin_cat,
                        memo=charge.evidence_reference,
                    ),
                    BalancedLineSpec(
                        account_code=revenue_acc,
                        direction=LedgerDirection.CREDIT,
                        amount_vnd=charge.amount_vnd,
                        financial_category=fin_cat,
                        memo=payload.decision_notes,
                    ),
                ],
                lock_order=False,
            )
            entry_id = entry.id
            charge.status = ProposedChargeStatus.APPROVED.value
            charge.journal_entry_id = entry.id
        else:
            charge.status = ProposedChargeStatus.REJECTED.value

        charge.decided_by_user_id = ctx.user_id
        charge.decided_at = now
        charge.decision_notes = payload.decision_notes
        charge.updated_at = now
        db.flush()

        resp = ProposedChargeResponse.model_validate(charge)
        return entry_id, resp.model_dump(mode="json", by_alias=False)

    _, body = execute_idempotent_operation(
        db,
        ctx,
        operation=f"settlement.charge.decide.{charge_id}",
        idempotency_key=idempotency_key,
        request_fingerprint=fingerprint,
        success_status_code=200,
        execute_fn=_run,
    )
    return ProposedChargeResponse.model_validate(body)


def allocate_liability_to_order(
    db: Session,
    ctx: TenantContext,
    *,
    order_id: UUID,
    payload: AllocateLiabilityToOrderInput,
    idempotency_key: str,
) -> FinancialJournalEntryResponse:
    """Explicitly allocate a reservation deposit or apply a rental prepayment against order AR.

    Never auto-converts deposits to revenue silently and never permits security deposit deduction.
    """
    fingerprint = compute_request_fingerprint(
        {
            "order_id": str(order_id),
            "source_category": payload.source_category.value,
            "amount_vnd": payload.amount_vnd,
            "reason": payload.reason,
        }
    )

    def _run() -> tuple[UUID | None, dict[str, Any]]:
        order = _lock_order(db, ctx.tenant_id, order_id)
        if order.status not in _RECEIPT_ALLOWED_ORDER_STATUSES:
            raise InvalidStateTransitionError(
                f"Cannot allocate liability while order status is '{order.status}'."
            )
        if order.financial_settlement_status == FinancialSettlementStatus.SETTLED.value:
            raise InvalidStateTransitionError(
                "Order is already financially settled; cannot post new allocations."
            )

        totals = _compute_order_totals(db, ctx.tenant_id, order)

        # Ensure the quoted rental charge AR obligation is explicitly posted on the ledger
        # before applying liabilities against AR_RENTAL_RECEIVABLE.
        if totals.posted_rental_charge_vnd == 0 and totals.rental_charge_due_vnd > 0:
            post_journal_entry_in_tx(
                db,
                ctx,
                order_id=order.id,
                operation_type=LedgerOperationType.POST_RENTAL_CHARGE,
                business_reference=f"{order.order_code}:RENTAL_CHARGE",
                verification_status=PaymentVerificationStatus.INTERNAL_OBLIGATION,
                description=f"Recognized rental charge obligation for {order.order_code}",
                lines=[
                    BalancedLineSpec(
                        account_code=FinancialAccountCode.AR_RENTAL_RECEIVABLE,
                        direction=LedgerDirection.DEBIT,
                        amount_vnd=totals.rental_charge_due_vnd,
                        financial_category=FinancialCategory.RENTAL_CHARGE,
                        memo="Quoted rental charge receivable",
                    ),
                    BalancedLineSpec(
                        account_code=FinancialAccountCode.REVENUE_RENTAL,
                        direction=LedgerDirection.CREDIT,
                        amount_vnd=totals.rental_charge_due_vnd,
                        financial_category=FinancialCategory.RENTAL_CHARGE,
                        memo="Rental service charge obligation",
                    ),
                ],
                lock_order=False,
            )

        receipt_cat = (
            ManualReceiptCategory.RESERVATION_DEPOSIT
            if payload.source_category == AllocationSourceCategory.RESERVATION_DEPOSIT
            else ManualReceiptCategory.RENTAL_PREPAYMENT
        )
        unallocated = totals.refundable_for_category(receipt_cat)
        committed_refunds = _committed_pending_refund_amount(
            db, ctx.tenant_id, order.id, receipt_cat
        )
        available = unallocated - committed_refunds
        if payload.amount_vnd > available:
            raise FinancialObligationExceededError(
                f"Allocation ({payload.amount_vnd:,} VND) exceeds unallocated, unreserved "
                f"{receipt_cat.value} liability ({max(0, available):,} VND)."
            )

        if payload.amount_vnd > totals.outstanding_rental_obligation_vnd:
            raise FinancialObligationExceededError(
                f"Allocation ({payload.amount_vnd:,} VND) exceeds remaining outstanding "
                f"rental/charge AR ({totals.outstanding_rental_obligation_vnd:,} VND)."
            )

        is_res_dep = payload.source_category == AllocationSourceCategory.RESERVATION_DEPOSIT
        liability_acc = (
            FinancialAccountCode.LIABILITY_RESERVATION_DEPOSIT
            if is_res_dep
            else FinancialAccountCode.LIABILITY_RENTAL_PREPAYMENT
        )
        op_type = (
            LedgerOperationType.ALLOCATE_RESERVATION_DEPOSIT
            if is_res_dep
            else LedgerOperationType.APPLY_RENTAL_PREPAYMENT
        )
        fin_cat = (
            FinancialCategory.DEPOSIT_ALLOCATION
            if is_res_dep
            else FinancialCategory.PREPAYMENT_APPLICATION
        )

        entry = post_journal_entry_in_tx(
            db,
            ctx,
            order_id=order.id,
            operation_type=op_type,
            business_reference=f"{order.order_code}:{op_type.value}",
            verification_status=PaymentVerificationStatus.INTERNAL_OBLIGATION,
            description=f"{op_type.value} for {order.order_code}: {payload.reason}",
            lines=[
                BalancedLineSpec(
                    account_code=liability_acc,
                    direction=LedgerDirection.DEBIT,
                    amount_vnd=payload.amount_vnd,
                    financial_category=fin_cat,
                    memo=payload.reason,
                ),
                BalancedLineSpec(
                    account_code=FinancialAccountCode.AR_RENTAL_RECEIVABLE,
                    direction=LedgerDirection.CREDIT,
                    amount_vnd=payload.amount_vnd,
                    financial_category=fin_cat,
                    memo=payload.reason,
                ),
            ],
            lock_order=False,
        )
        resp = _build_entry_response(db, ctx.tenant_id, entry)
        return entry.id, resp.model_dump(mode="json", by_alias=False)

    _, body = execute_idempotent_operation(
        db,
        ctx,
        operation=f"settlement.alloc.{order_id}",
        idempotency_key=idempotency_key,
        request_fingerprint=fingerprint,
        success_status_code=201,
        execute_fn=_run,
    )
    return FinancialJournalEntryResponse.model_validate(body)


def finalize_order_settlement(
    db: Session,
    ctx: TenantContext,
    *,
    order_id: UUID,
    settings: Settings,
) -> OrderFinancialSummaryResponse:
    order = _lock_order(db, ctx.tenant_id, order_id)

    if order.financial_settlement_status == FinancialSettlementStatus.SETTLED.value:
        return get_order_financial_summary(db, ctx, order_id=order.id, settings=settings)

    totals = _compute_order_totals(db, ctx.tenant_id, order)
    blockers = _compute_settlement_blockers(order, totals)
    if blockers:
        raise SettlementBlockedError(" ".join(blockers))

    order.financial_settlement_status = FinancialSettlementStatus.SETTLED.value
    order.updated_at = datetime.now(UTC)
    db.commit()
    return get_order_financial_summary(db, ctx, order_id=order.id, settings=settings)
