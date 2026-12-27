from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import (
    AppError,
    IdempotencyConflictError,
    IdempotencyInProgressError,
    LedgerReversalError,
    LedgerUnbalancedError,
    ResourceNotFoundError,
    extract_pg_sqlstate,
)
from app.modules.finance.ledger_schemas import (
    FinancialJournalEntryResponse,
    FinancialJournalLineResponse,
    FinancialReversalResponse,
    JournalLineInput,
    PostJournalEntryRequest,
    ReverseJournalEntryRequest,
)
from app.modules.finance.models import (
    CANONICAL_ACCOUNTS,
    FinancialAccount,
    FinancialAccountCode,
    FinancialCategory,
    FinancialIdempotencyRecord,
    FinancialIdempotencyStatus,
    FinancialJournalEntry,
    FinancialJournalLine,
    FinancialReversal,
    LedgerDirection,
    LedgerOperationType,
    PaymentVerificationStatus,
)
from app.modules.rental.models import FinancialSettlementStatus, RentalOrder
from app.modules.tenancy.context import TenantContext

IDEMPOTENCY_PROCESSING_LEASE = timedelta(minutes=5)

_LIABILITY_ACCOUNT_CODES = frozenset(
    {
        FinancialAccountCode.LIABILITY_RESERVATION_DEPOSIT.value,
        FinancialAccountCode.LIABILITY_RENTAL_PREPAYMENT.value,
        FinancialAccountCode.LIABILITY_SECURITY_DEPOSIT.value,
    }
)


@dataclass(frozen=True, slots=True)
class BalancedLineSpec:
    account_code: FinancialAccountCode
    direction: LedgerDirection
    amount_vnd: int
    financial_category: FinancialCategory
    memo: str | None = None


def compute_request_fingerprint(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def validate_vnd_amount(amount: object) -> int:
    """Strictly validate exact positive integer VND (rejects floats and booleans)."""
    if isinstance(amount, bool) or not isinstance(amount, int):
        raise LedgerUnbalancedError("Monetary amounts must be exact integer VND (no floats).")
    if amount <= 0:
        raise LedgerUnbalancedError("Monetary amounts must be strictly greater than zero VND.")
    return amount


def validate_balanced_lines(lines: list[BalancedLineSpec]) -> tuple[int, int]:
    """Verify double-entry balance: exact positive integer VND, >= 2 lines, debits == credits."""
    if len(lines) < 2:
        raise LedgerUnbalancedError("A double-entry journal entry requires at least 2 lines.")

    total_debit = 0
    total_credit = 0
    for line in lines:
        amt = validate_vnd_amount(line.amount_vnd)
        if line.direction == LedgerDirection.DEBIT:
            total_debit += amt
        elif line.direction == LedgerDirection.CREDIT:
            total_credit += amt
        else:
            raise LedgerUnbalancedError(f"Unsupported ledger direction: {line.direction}")

    if total_debit <= 0 or total_credit <= 0 or total_debit != total_credit:
        raise LedgerUnbalancedError(
            f"Journal entry is unbalanced: debits={total_debit} VND != credits={total_credit} VND."
        )
    return total_debit, total_credit


def ensure_tenant_accounts(
    db: Session,
    tenant_id: UUID,
) -> dict[str, FinancialAccount]:
    """Idempotently provision and return the tenant's canonical chart of accounts."""
    rows = [
        {
            "id": uuid4(),
            "tenant_id": tenant_id,
            "code": code.value,
            "name": name,
            "account_type": acc_type.value,
            "normal_balance": normal_balance.value,
        }
        for code, name, acc_type, normal_balance in CANONICAL_ACCOUNTS
    ]
    stmt = pg_insert(FinancialAccount).values(rows).on_conflict_do_nothing(
        index_elements=["tenant_id", "code"]
    )
    db.execute(stmt)
    db.flush()

    accounts = list(
        db.scalars(
            select(FinancialAccount)
            .where(FinancialAccount.tenant_id == tenant_id)
            .order_by(FinancialAccount.code.asc())
        ).all()
    )
    return {acc.code: acc for acc in accounts}


def _lock_tenant_order(db: Session, tenant_id: UUID, order_id: UUID) -> RentalOrder:
    order = db.scalar(
        select(RentalOrder)
        .where(RentalOrder.tenant_id == tenant_id, RentalOrder.id == order_id)
        .with_for_update()
    )
    if order is None:
        raise ResourceNotFoundError("Rental order was not found for the current tenant.")
    return order


def _generate_entry_number(operation_type: LedgerOperationType) -> str:
    prefix_map = {
        LedgerOperationType.POST_RENTAL_CHARGE: "JE-CHG",
        LedgerOperationType.RECORD_RESERVATION_DEPOSIT_RECEIPT: "JE-RDEP",
        LedgerOperationType.RECORD_RENTAL_PREPAYMENT_RECEIPT: "JE-PREP",
        LedgerOperationType.RECORD_SECURITY_DEPOSIT_RECEIPT: "JE-SDEP",
        LedgerOperationType.ALLOCATE_RESERVATION_DEPOSIT: "JE-ALLOC",
        LedgerOperationType.APPLY_RENTAL_PREPAYMENT: "JE-APPLY",
        LedgerOperationType.POST_APPROVED_DAMAGE_CHARGE: "JE-DMG",
        LedgerOperationType.POST_APPROVED_LATE_CHARGE: "JE-LATE",
        LedgerOperationType.RECORD_REFUND: "JE-REF",
        LedgerOperationType.POST_REVERSAL: "JE-REV",
    }
    prefix = prefix_map.get(operation_type, "JE")
    ts = datetime.now(UTC).strftime("%Y%m%d%H%M%S")
    suffix = uuid4().hex[:8].upper()
    return f"{prefix}-{ts}-{suffix}"


def _build_entry_response(
    db: Session,
    tenant_id: UUID,
    entry: FinancialJournalEntry,
) -> FinancialJournalEntryResponse:
    lines = list(
        db.scalars(
            select(FinancialJournalLine)
            .where(
                FinancialJournalLine.tenant_id == tenant_id,
                FinancialJournalLine.journal_entry_id == entry.id,
            )
            .order_by(FinancialJournalLine.line_index.asc())
        ).all()
    )
    account_ids = {line.account_id for line in lines}
    accounts_by_id: dict[UUID, FinancialAccount] = {}
    if account_ids:
        accounts = db.scalars(
            select(FinancialAccount).where(
                FinancialAccount.tenant_id == tenant_id,
                FinancialAccount.id.in_(account_ids),
            )
        ).all()
        accounts_by_id = {acc.id: acc for acc in accounts}

    reversed_by = db.scalar(
        select(FinancialReversal.reversal_entry_id).where(
            FinancialReversal.tenant_id == tenant_id,
            FinancialReversal.original_entry_id == entry.id,
        )
    )
    reverses = db.scalar(
        select(FinancialReversal.original_entry_id).where(
            FinancialReversal.tenant_id == tenant_id,
            FinancialReversal.reversal_entry_id == entry.id,
        )
    )

    return FinancialJournalEntryResponse(
        id=entry.id,
        tenant_id=entry.tenant_id,
        order_id=entry.order_id,
        entry_number=entry.entry_number,
        operation_type=LedgerOperationType(entry.operation_type),
        business_reference=entry.business_reference,
        verification_status=PaymentVerificationStatus(entry.verification_status),
        currency=entry.currency,
        total_debit_vnd=entry.total_debit_vnd,
        total_credit_vnd=entry.total_credit_vnd,
        description=entry.description,
        posted_by_user_id=entry.posted_by_user_id,
        posted_at=entry.posted_at,
        reversed_by_entry_id=reversed_by,
        reverses_entry_id=reverses,
        lines=[
            FinancialJournalLineResponse(
                id=line.id,
                journal_entry_id=line.journal_entry_id,
                account_id=line.account_id,
                account_code=accounts_by_id[line.account_id].code,
                account_name=accounts_by_id[line.account_id].name,
                order_id=line.order_id,
                line_index=line.line_index,
                direction=LedgerDirection(line.direction),
                amount_vnd=line.amount_vnd,
                financial_category=FinancialCategory(line.financial_category),
                memo=line.memo,
            )
            for line in lines
        ],
    )


def execute_idempotent_operation(
    db: Session,
    ctx: TenantContext,
    *,
    operation: str,
    idempotency_key: str,
    request_fingerprint: str,
    success_status_code: int,
    execute_fn: Callable[[], tuple[UUID | None, dict[str, Any]]],
) -> tuple[int, dict[str, Any]]:
    """Run a tenant-scoped financial operation under recoverable idempotency locking.

    Scope: (tenant_id, operation, idempotency_key).
    - completed + same hash -> replay stored result without side effects.
    - same key + different hash -> 409 IDEMPOTENCY_KEY_CONFLICT.
    - processing (unexpired) -> 409 IDEMPOTENCY_IN_PROGRESS.
    - processing (expired/abandoned) or failed -> safely reclaimed and re-executed.
    """
    cleaned_key = idempotency_key.strip()
    if len(cleaned_key) < 4 or len(cleaned_key) > 128:
        raise LedgerUnbalancedError("Idempotency-Key must be between 4 and 128 characters.")

    now = datetime.now(UTC)
    lease_expiry = now + IDEMPOTENCY_PROCESSING_LEASE

    record = db.scalar(
        select(FinancialIdempotencyRecord)
        .where(
            FinancialIdempotencyRecord.tenant_id == ctx.tenant_id,
            FinancialIdempotencyRecord.operation == operation,
            FinancialIdempotencyRecord.idempotency_key == cleaned_key,
        )
        .with_for_update()
    )

    is_fresh = False
    if record is None:
        try:
            with db.begin_nested():
                record = FinancialIdempotencyRecord(
                    id=uuid4(),
                    tenant_id=ctx.tenant_id,
                    operation=operation,
                    idempotency_key=cleaned_key,
                    request_hash=request_fingerprint,
                    status=FinancialIdempotencyStatus.PROCESSING.value,
                    actor_user_id=ctx.user_id,
                    started_at=now,
                    updated_at=now,
                    expires_at=lease_expiry,
                )
                db.add(record)
                db.flush()
                is_fresh = True
        except IntegrityError as exc:
            if extract_pg_sqlstate(exc.orig) != "23505":
                raise
            # Another concurrent worker inserted the idempotency row first; lock and inspect it.
            record = db.scalar(
                select(FinancialIdempotencyRecord)
                .where(
                    FinancialIdempotencyRecord.tenant_id == ctx.tenant_id,
                    FinancialIdempotencyRecord.operation == operation,
                    FinancialIdempotencyRecord.idempotency_key == cleaned_key,
                )
                .with_for_update()
            )
            if record is None:
                raise IdempotencyInProgressError() from exc

    # Existing record evaluation
    if not is_fresh:
        if record.request_hash != request_fingerprint:
            raise IdempotencyConflictError()

        if record.status == FinancialIdempotencyStatus.COMPLETED.value:
            if record.response_body_json is None or record.response_status_code is None:
                raise IdempotencyInProgressError()
            return record.response_status_code, dict(record.response_body_json)

        if (
            record.status == FinancialIdempotencyStatus.PROCESSING.value
            and record.expires_at > now
        ):
            raise IdempotencyInProgressError()

        # Previously failed (recoverable) or expired/abandoned processing record: reclaim lease.
        record.status = FinancialIdempotencyStatus.PROCESSING.value
        record.actor_user_id = ctx.user_id
        record.updated_at = now
        record.expires_at = lease_expiry
        record.error_code = None
        record.error_message = None
        db.flush()

    try:
        with db.begin_nested():
            result_entry_id, response_payload = execute_fn()
    except AppError as exc:
        record.status = FinancialIdempotencyStatus.FAILED.value
        record.error_code = exc.code
        record.error_message = exc.message[:500]
        record.updated_at = datetime.now(UTC)
        db.commit()
        raise
    except Exception:
        db.rollback()
        raise

    record.status = FinancialIdempotencyStatus.COMPLETED.value
    record.result_entry_id = result_entry_id
    record.response_status_code = success_status_code
    record.response_body_json = response_payload
    record.updated_at = datetime.now(UTC)
    db.commit()
    return success_status_code, response_payload


def post_journal_entry_in_tx(
    db: Session,
    ctx: TenantContext,
    *,
    order_id: UUID | None,
    operation_type: LedgerOperationType,
    business_reference: str,
    verification_status: PaymentVerificationStatus,
    description: str,
    lines: list[BalancedLineSpec],
    lock_order: bool = True,
) -> FinancialJournalEntry:
    """Create a balanced double-entry journal entry inside the caller's active transaction."""
    if operation_type == LedgerOperationType.POST_REVERSAL:
        raise LedgerReversalError(
            "Reversal entries must be posted through the dedicated reversal operation."
        )

    total_debit, total_credit = validate_balanced_lines(lines)

    if order_id is not None:
        if lock_order:
            _lock_tenant_order(db, ctx.tenant_id, order_id)
        else:
            order_exists = db.scalar(
                select(RentalOrder.id).where(
                    RentalOrder.tenant_id == ctx.tenant_id,
                    RentalOrder.id == order_id,
                )
            )
            if order_exists is None:
                raise ResourceNotFoundError("Rental order was not found for the current tenant.")

    accounts = ensure_tenant_accounts(db, ctx.tenant_id)
    now = datetime.now(UTC)
    entry = FinancialJournalEntry(
        id=uuid4(),
        tenant_id=ctx.tenant_id,
        order_id=order_id,
        entry_number=_generate_entry_number(operation_type),
        operation_type=operation_type.value,
        business_reference=business_reference.strip(),
        verification_status=verification_status.value,
        currency="VND",
        total_debit_vnd=total_debit,
        total_credit_vnd=total_credit,
        description=description.strip(),
        posted_by_user_id=ctx.user_id,
        posted_at=now,
    )
    db.add(entry)
    db.flush()

    journal_lines = [
        FinancialJournalLine(
            id=uuid4(),
            tenant_id=ctx.tenant_id,
            journal_entry_id=entry.id,
            account_id=accounts[spec.account_code.value].id,
            order_id=order_id,
            line_index=idx,
            direction=spec.direction.value,
            amount_vnd=spec.amount_vnd,
            financial_category=spec.financial_category.value,
            memo=spec.memo,
        )
        for idx, spec in enumerate(lines, start=1)
    ]
    db.add_all(journal_lines)
    db.flush()
    return entry


def post_journal_entry(
    db: Session,
    ctx: TenantContext,
    *,
    payload: PostJournalEntryRequest,
    idempotency_key: str,
) -> FinancialJournalEntryResponse:
    """Idempotently post a balanced double-entry journal entry."""
    fingerprint = compute_request_fingerprint(
        {
            "order_id": str(payload.order_id) if payload.order_id else None,
            "operation_type": payload.operation_type.value,
            "business_reference": payload.business_reference,
            "verification_status": payload.verification_status.value,
            "description": payload.description,
            "lines": [
                {
                    "account_code": line.account_code.value,
                    "direction": line.direction.value,
                    "amount_vnd": line.amount_vnd,
                    "financial_category": line.financial_category.value,
                    "memo": line.memo,
                }
                for line in payload.lines
            ],
        }
    )

    def _run() -> tuple[UUID | None, dict[str, Any]]:
        specs = [
            BalancedLineSpec(
                account_code=line.account_code,
                direction=line.direction,
                amount_vnd=line.amount_vnd,
                financial_category=line.financial_category,
                memo=line.memo,
            )
            for line in payload.lines
        ]
        entry = post_journal_entry_in_tx(
            db,
            ctx,
            order_id=payload.order_id,
            operation_type=payload.operation_type,
            business_reference=payload.business_reference,
            verification_status=payload.verification_status,
            description=payload.description,
            lines=specs,
        )
        response = _build_entry_response(db, ctx.tenant_id, entry)
        return entry.id, response.model_dump(mode="json", by_alias=False)

    _, body = execute_idempotent_operation(
        db,
        ctx,
        operation=f"ledger.post.{payload.operation_type.value}",
        idempotency_key=idempotency_key,
        request_fingerprint=fingerprint,
        success_status_code=201,
        execute_fn=_run,
    )
    return FinancialJournalEntryResponse.model_validate(body)


def _compute_order_account_net_credit(
    db: Session,
    tenant_id: UUID,
    order_id: UUID,
    account_id: UUID,
) -> int:
    """Return exact integer VND net credit balance (credits - debits) for an order/account."""
    rows = db.execute(
        select(
            FinancialJournalLine.direction,
            func.coalesce(func.sum(FinancialJournalLine.amount_vnd), 0),
        )
        .where(
            FinancialJournalLine.tenant_id == tenant_id,
            FinancialJournalLine.order_id == order_id,
            FinancialJournalLine.account_id == account_id,
        )
        .group_by(FinancialJournalLine.direction)
    ).all()
    credits_sum = 0
    debits_sum = 0
    for direction, total in rows:
        if direction == LedgerDirection.CREDIT.value:
            credits_sum = int(total)
        elif direction == LedgerDirection.DEBIT.value:
            debits_sum = int(total)
    return credits_sum - debits_sum


def _validate_reversal_preserves_non_negative_obligations(
    db: Session,
    tenant_id: UUID,
    original_entry: FinancialJournalEntry,
    original_lines: list[FinancialJournalLine],
) -> None:
    """Reject reversal if reversing it would drive a liability or receivable obligation negative."""
    if original_entry.order_id is None:
        return

    account_ids = {line.account_id for line in original_lines}
    accounts_by_id = {
        acc.id: acc
        for acc in db.scalars(
            select(FinancialAccount).where(
                FinancialAccount.tenant_id == tenant_id,
                FinancialAccount.id.in_(account_ids),
            )
        ).all()
    }

    for line in original_lines:
        acc = accounts_by_id[line.account_id]
        # Reversing a credit on a liability account (e.g., deposit receipt) posts a debit.
        # If funds were already partially/fully refunded, reversing would produce < 0 held deposit!
        if acc.code in _LIABILITY_ACCOUNT_CODES and line.direction == LedgerDirection.CREDIT.value:
            current_net_credit = _compute_order_account_net_credit(
                db, tenant_id, original_entry.order_id, acc.id
            )
            if current_net_credit - line.amount_vnd < 0:
                raise LedgerReversalError(
                    f"Cannot reverse entry {original_entry.entry_number}: "
                    f"{acc.code} net held amount ({current_net_credit} VND) is already partially "
                    "or fully refunded/settled; reversing would cause a negative obligation."
                )

        # Reversing a debit on AR receivable (charge posting) reduces AR; ensure AR stays >= 0.
        if (
            acc.code == FinancialAccountCode.AR_RENTAL_RECEIVABLE.value
            and line.direction == LedgerDirection.DEBIT.value
        ):
            current_net_debit = -_compute_order_account_net_credit(
                db, tenant_id, original_entry.order_id, acc.id
            )
            if current_net_debit - line.amount_vnd < 0:
                raise LedgerReversalError(
                    f"Cannot reverse entry {original_entry.entry_number}: "
                    "reversing this receivable posting would result in a negative obligation."
                )


def reverse_journal_entry(
    db: Session,
    ctx: TenantContext,
    *,
    entry_id: UUID,
    payload: ReverseJournalEntryRequest,
    idempotency_key: str,
) -> FinancialReversalResponse:
    """Append a balancing mirror reversal entry without altering the original entry."""
    fingerprint = compute_request_fingerprint(
        {"entry_id": str(entry_id), "reason": payload.reason}
    )

    def _run() -> tuple[UUID | None, dict[str, Any]]:
        original = db.scalar(
            select(FinancialJournalEntry)
            .where(
                FinancialJournalEntry.tenant_id == ctx.tenant_id,
                FinancialJournalEntry.id == entry_id,
            )
            .with_for_update()
        )
        if original is None:
            raise ResourceNotFoundError(
                "Financial journal entry was not found for the current tenant."
            )

        locked_order: RentalOrder | None = None
        if original.order_id is not None:
            locked_order = _lock_tenant_order(db, ctx.tenant_id, original.order_id)

        if original.operation_type == LedgerOperationType.POST_REVERSAL.value:
            raise LedgerReversalError("Cannot reverse a reversal journal entry.")

        existing_reversal = db.scalar(
            select(FinancialReversal).where(
                FinancialReversal.tenant_id == ctx.tenant_id,
                FinancialReversal.original_entry_id == original.id,
            )
        )
        if existing_reversal is not None:
            raise LedgerReversalError(
                f"Journal entry {original.entry_number} has already been reversed."
            )

        original_lines = list(
            db.scalars(
                select(FinancialJournalLine)
                .where(
                    FinancialJournalLine.tenant_id == ctx.tenant_id,
                    FinancialJournalLine.journal_entry_id == original.id,
                )
                .order_by(FinancialJournalLine.line_index.asc())
            ).all()
        )
        if len(original_lines) < 2:
            raise LedgerReversalError("Original journal entry has invalid line structure.")

        _validate_reversal_preserves_non_negative_obligations(
            db, ctx.tenant_id, original, original_lines
        )

        now = datetime.now(UTC)
        reversal_entry = FinancialJournalEntry(
            id=uuid4(),
            tenant_id=ctx.tenant_id,
            order_id=original.order_id,
            entry_number=_generate_entry_number(LedgerOperationType.POST_REVERSAL),
            operation_type=LedgerOperationType.POST_REVERSAL.value,
            business_reference=f"REVERSAL:{original.entry_number}",
            verification_status=original.verification_status,
            currency="VND",
            total_debit_vnd=original.total_credit_vnd,
            total_credit_vnd=original.total_debit_vnd,
            description=f"Reversal of {original.entry_number}: {payload.reason}",
            posted_by_user_id=ctx.user_id,
            posted_at=now,
        )
        db.add(reversal_entry)
        db.flush()

        mirror_lines = [
            FinancialJournalLine(
                id=uuid4(),
                tenant_id=ctx.tenant_id,
                journal_entry_id=reversal_entry.id,
                account_id=orig_line.account_id,
                order_id=orig_line.order_id,
                line_index=orig_line.line_index,
                direction=(
                    LedgerDirection.CREDIT.value
                    if orig_line.direction == LedgerDirection.DEBIT.value
                    else LedgerDirection.DEBIT.value
                ),
                amount_vnd=orig_line.amount_vnd,
                financial_category=FinancialCategory.REVERSAL.value,
                memo=f"Mirror of {original.entry_number} line {orig_line.line_index}",
            )
            for orig_line in original_lines
        ]
        db.add_all(mirror_lines)
        db.flush()

        reversal_row = FinancialReversal(
            id=uuid4(),
            tenant_id=ctx.tenant_id,
            original_entry_id=original.id,
            reversal_entry_id=reversal_entry.id,
            reason=payload.reason,
            actor_user_id=ctx.user_id,
            created_at=now,
        )
        db.add(reversal_row)
        try:
            db.flush()
        except IntegrityError as exc:
            if extract_pg_sqlstate(exc.orig) == "23505":
                raise LedgerReversalError(
                    f"Journal entry {original.entry_number} has already been reversed."
                ) from exc
            raise

        # If a historical entry on an already-settled order is reversed, atomically reopen
        # settlement status so the order never falsely reports 'settled' after reversal.
        if (
            locked_order is not None
            and locked_order.financial_settlement_status
            == FinancialSettlementStatus.SETTLED.value
        ):
            locked_order.financial_settlement_status = (
                FinancialSettlementStatus.PENDING_SETTLEMENT.value
            )
            locked_order.updated_at = now
            db.flush()

        entry_resp = _build_entry_response(db, ctx.tenant_id, reversal_entry)
        resp = FinancialReversalResponse(
            id=reversal_row.id,
            tenant_id=reversal_row.tenant_id,
            original_entry_id=reversal_row.original_entry_id,
            reversal_entry_id=reversal_row.reversal_entry_id,
            reason=reversal_row.reason,
            actor_user_id=reversal_row.actor_user_id,
            created_at=reversal_row.created_at,
            reversal_entry=entry_resp,
        )
        return reversal_entry.id, resp.model_dump(mode="json", by_alias=False)

    _, body = execute_idempotent_operation(
        db,
        ctx,
        operation=f"ledger.reverse.{entry_id}",
        idempotency_key=idempotency_key,
        request_fingerprint=fingerprint,
        success_status_code=201,
        execute_fn=_run,
    )
    return FinancialReversalResponse.model_validate(body)


def list_accounts(db: Session, ctx: TenantContext) -> list[FinancialAccount]:
    accounts_map = ensure_tenant_accounts(db, ctx.tenant_id)
    db.commit()
    return list(accounts_map.values())


def list_journal_entries(
    db: Session,
    ctx: TenantContext,
    *,
    order_id: UUID | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[FinancialJournalEntryResponse], int]:
    filters = [FinancialJournalEntry.tenant_id == ctx.tenant_id]
    if order_id is not None:
        filters.append(FinancialJournalEntry.order_id == order_id)

    total = int(
        db.scalar(select(func.count(FinancialJournalEntry.id)).where(*filters)) or 0
    )
    entries = list(
        db.scalars(
            select(FinancialJournalEntry)
            .where(*filters)
            .order_by(FinancialJournalEntry.posted_at.desc(), FinancialJournalEntry.id.desc())
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return [_build_entry_response(db, ctx.tenant_id, e) for e in entries], total


def get_journal_entry(
    db: Session,
    ctx: TenantContext,
    *,
    entry_id: UUID,
) -> FinancialJournalEntryResponse:
    entry = db.scalar(
        select(FinancialJournalEntry).where(
            FinancialJournalEntry.tenant_id == ctx.tenant_id,
            FinancialJournalEntry.id == entry_id,
        )
    )
    if entry is None:
        raise ResourceNotFoundError(
            "Financial journal entry was not found for the current tenant."
        )
    return _build_entry_response(db, ctx.tenant_id, entry)


def build_lines_from_inputs(inputs: list[JournalLineInput]) -> list[BalancedLineSpec]:
    return [
        BalancedLineSpec(
            account_code=item.account_code,
            direction=item.direction,
            amount_vnd=item.amount_vnd,
            financial_category=item.financial_category,
            memo=item.memo,
        )
        for item in inputs
    ]
