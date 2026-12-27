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
