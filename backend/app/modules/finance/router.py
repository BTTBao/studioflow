from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, status
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import FinanceSandboxBlockedError
from app.db.session import get_db
from app.modules.catalog.schemas import PaginatedResponse
from app.modules.finance.ledger_schemas import (
    FinancialAccountResponse,
    FinancialJournalEntryResponse,
    FinancialReversalResponse,
    PostJournalEntryRequest,
    ReverseJournalEntryRequest,
)
from app.modules.finance.ledger_service import (
    get_journal_entry,
    list_accounts,
    list_journal_entries,
    post_journal_entry,
    reverse_journal_entry,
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
from app.modules.finance.settlement_service import (
    allocate_liability_to_order,
    approve_refund_request,
    create_refund_request,
    decide_proposed_charge,
    finalize_order_settlement,
    get_order_financial_summary,
    propose_charge,
    record_manual_receipt,
    record_refund_disbursement,
    reject_refund_request,
)
from app.modules.rbac.constants import PermissionCode
from app.modules.tenancy.context import TenantContext
from app.modules.tenancy.dependencies import require_tenant_permission

router = APIRouter(prefix="/api/v1/finance", tags=["finance"])


def _require_finance_sandbox(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    if not settings.is_finance_sandbox_allowed:
        raise FinanceSandboxBlockedError()
    return settings


@router.get(
    "/accounts",
    response_model=list[FinancialAccountResponse],
    status_code=status.HTTP_200_OK,
)
def get_finance_accounts(
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.FINANCE_LEDGER_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> list[FinancialAccountResponse]:
    accounts = list_accounts(db, ctx)
    return [FinancialAccountResponse.model_validate(acc) for acc in accounts]


@router.get(
    "/journal-entries",
    response_model=PaginatedResponse[FinancialJournalEntryResponse],
    status_code=status.HTTP_200_OK,
)
def get_finance_journal_entries(
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.FINANCE_LEDGER_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
    order_id: Annotated[UUID | None, Query(alias="orderId")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PaginatedResponse[FinancialJournalEntryResponse]:
    items, total = list_journal_entries(db, ctx, order_id=order_id, limit=limit, offset=offset)
    return PaginatedResponse(items=items, total=total, limit=limit, offset=offset)


@router.get(
    "/journal-entries/{entry_id}",
    response_model=FinancialJournalEntryResponse,
    status_code=status.HTTP_200_OK,
)
def get_finance_journal_entry_detail(
    entry_id: UUID,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.FINANCE_LEDGER_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> FinancialJournalEntryResponse:
    return get_journal_entry(db, ctx, entry_id=entry_id)


@router.post(
    "/journal-entries",
    response_model=FinancialJournalEntryResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_finance_journal_entry(
    payload: PostJournalEntryRequest,
    request: Request,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.FINANCE_RECEIPT_RECORD)),
    ],
    db: Annotated[Session, Depends(get_db)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=4, max_length=128)],
) -> FinancialJournalEntryResponse:
    _require_finance_sandbox(request)
    return post_journal_entry(db, ctx, payload=payload, idempotency_key=idempotency_key)


@router.post(
    "/journal-entries/{entry_id}/reverse",
    response_model=FinancialReversalResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_finance_journal_reversal(
    entry_id: UUID,
    payload: ReverseJournalEntryRequest,
    request: Request,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.FINANCE_REVERSAL_POST)),
    ],
    db: Annotated[Session, Depends(get_db)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=4, max_length=128)],
) -> FinancialReversalResponse:
    _require_finance_sandbox(request)
    return reverse_journal_entry(
        db,
        ctx,
        entry_id=entry_id,
        payload=payload,
        idempotency_key=idempotency_key,
    )


@router.get(
    "/orders/{order_id}/summary",
    response_model=OrderFinancialSummaryResponse,
    status_code=status.HTTP_200_OK,
)
def get_finance_order_summary(
    order_id: UUID,
    request: Request,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.FINANCE_LEDGER_READ)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> OrderFinancialSummaryResponse:
    settings: Settings = request.app.state.settings
    return get_order_financial_summary(db, ctx, order_id=order_id, settings=settings)


@router.post(
    "/orders/{order_id}/receipts",
    response_model=ManualReceiptResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_order_manual_receipt(
    order_id: UUID,
    payload: RecordManualReceiptRequest,
    request: Request,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.FINANCE_RECEIPT_RECORD)),
    ],
    db: Annotated[Session, Depends(get_db)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=4, max_length=128)],
) -> ManualReceiptResponse:
    _require_finance_sandbox(request)
    return record_manual_receipt(
        db,
        ctx,
        order_id=order_id,
        payload=payload,
        idempotency_key=idempotency_key,
    )


@router.post(
    "/orders/{order_id}/refund-requests",
    response_model=RefundRequestResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_order_refund_request(
    order_id: UUID,
    payload: CreateRefundRequestInput,
    request: Request,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.FINANCE_REFUND_REQUEST)),
    ],
    db: Annotated[Session, Depends(get_db)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=4, max_length=128)],
) -> RefundRequestResponse:
    _require_finance_sandbox(request)
    return create_refund_request(
        db,
        ctx,
        order_id=order_id,
        payload=payload,
        idempotency_key=idempotency_key,
    )


@router.post(
    "/refund-requests/{refund_request_id}/approve",
    response_model=RefundRequestResponse,
    status_code=status.HTTP_200_OK,
)
def post_approve_refund_request(
    refund_request_id: UUID,
    payload: DecideRefundRequestInput,
    request: Request,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.FINANCE_REFUND_APPROVE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> RefundRequestResponse:
    settings = _require_finance_sandbox(request)
    return approve_refund_request(
        db,
        ctx,
        refund_request_id=refund_request_id,
        payload=payload,
        require_distinct_approver=settings.finance_require_distinct_refund_approver,
    )


@router.post(
    "/refund-requests/{refund_request_id}/reject",
    response_model=RefundRequestResponse,
    status_code=status.HTTP_200_OK,
)
def post_reject_refund_request(
    refund_request_id: UUID,
    payload: DecideRefundRequestInput,
    request: Request,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.FINANCE_REFUND_APPROVE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> RefundRequestResponse:
    _require_finance_sandbox(request)
    return reject_refund_request(
        db,
        ctx,
        refund_request_id=refund_request_id,
        payload=payload,
    )


@router.post(
    "/refund-requests/{refund_request_id}/record",
    response_model=RefundRequestResponse,
    status_code=status.HTTP_200_OK,
)
def post_record_refund_disbursement(
    refund_request_id: UUID,
    payload: RecordRefundDisbursementInput,
    request: Request,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.FINANCE_REFUND_RECORD)),
    ],
    db: Annotated[Session, Depends(get_db)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=4, max_length=128)],
) -> RefundRequestResponse:
    _require_finance_sandbox(request)
    return record_refund_disbursement(
        db,
        ctx,
        refund_request_id=refund_request_id,
        payload=payload,
        idempotency_key=idempotency_key,
    )


@router.post(
    "/orders/{order_id}/proposed-charges",
    response_model=ProposedChargeResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_propose_charge(
    order_id: UUID,
    payload: ProposeChargeInput,
    request: Request,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.FINANCE_CHARGE_PROPOSE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> ProposedChargeResponse:
    _require_finance_sandbox(request)
    return propose_charge(db, ctx, order_id=order_id, payload=payload)


@router.post(
    "/proposed-charges/{charge_id}/decide",
    response_model=ProposedChargeResponse,
    status_code=status.HTTP_200_OK,
)
def post_decide_proposed_charge(
    charge_id: UUID,
    payload: DecideProposedChargeInput,
    request: Request,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.FINANCE_CHARGE_DECIDE)),
    ],
    db: Annotated[Session, Depends(get_db)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=4, max_length=128)],
) -> ProposedChargeResponse:
    _require_finance_sandbox(request)
    return decide_proposed_charge(
        db,
        ctx,
        charge_id=charge_id,
        payload=payload,
        idempotency_key=idempotency_key,
    )


@router.post(
    "/orders/{order_id}/allocations",
    response_model=FinancialJournalEntryResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_order_liability_allocation(
    order_id: UUID,
    payload: AllocateLiabilityToOrderInput,
    request: Request,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.FINANCE_SETTLEMENT_FINALIZE)),
    ],
    db: Annotated[Session, Depends(get_db)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=4, max_length=128)],
) -> FinancialJournalEntryResponse:
    _require_finance_sandbox(request)
    return allocate_liability_to_order(
        db,
        ctx,
        order_id=order_id,
        payload=payload,
        idempotency_key=idempotency_key,
    )


@router.post(
    "/orders/{order_id}/settle",
    response_model=OrderFinancialSummaryResponse,
    status_code=status.HTTP_200_OK,
)
def post_finalize_order_settlement(
    order_id: UUID,
    request: Request,
    ctx: Annotated[
        TenantContext,
        Depends(require_tenant_permission(PermissionCode.FINANCE_SETTLEMENT_FINALIZE)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> OrderFinancialSummaryResponse:
    settings = _require_finance_sandbox(request)
    return finalize_order_settlement(db, ctx, order_id=order_id, settings=settings)
