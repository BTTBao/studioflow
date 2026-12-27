from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator

from app.modules.finance.models import (
    FinancialAccountCode,
    FinancialAccountType,
    FinancialCategory,
    LedgerDirection,
    LedgerOperationType,
    NormalBalance,
    PaymentVerificationStatus,
)


class FinancialAccountResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    tenant_id: UUID = Field(serialization_alias="tenantId")
    code: FinancialAccountCode
    name: str
    account_type: FinancialAccountType = Field(serialization_alias="accountType")
    normal_balance: NormalBalance = Field(serialization_alias="normalBalance")
    created_at: datetime = Field(serialization_alias="createdAt")


class JournalLineInput(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    account_code: FinancialAccountCode = Field(alias="accountCode")
    direction: LedgerDirection
    amount_vnd: StrictInt = Field(alias="amountVnd", gt=0)
    financial_category: FinancialCategory = Field(alias="financialCategory")
    memo: str | None = Field(default=None, max_length=500)


class PostJournalEntryRequest(BaseModel):
    """Low-level balanced double-entry posting contract (exact integer VND only)."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    order_id: UUID | None = Field(default=None, alias="orderId")
    operation_type: LedgerOperationType = Field(alias="operationType")
    business_reference: str = Field(alias="businessReference", min_length=2, max_length=200)
    verification_status: PaymentVerificationStatus = Field(
        default=PaymentVerificationStatus.INTERNAL_OBLIGATION,
        alias="verificationStatus",
    )
    description: str = Field(min_length=2, max_length=500)
    lines: list[JournalLineInput] = Field(min_length=2, max_length=20)

    @field_validator("business_reference", "description")
    @classmethod
    def _strip_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Field must contain at least 2 non-whitespace characters.")
        return cleaned


class ReverseJournalEntryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    reason: str = Field(min_length=3, max_length=500)

    @field_validator("reason")
    @classmethod
    def _strip_reason(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("Reversal reason must contain at least 3 non-whitespace characters.")
        return cleaned


class FinancialJournalLineResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    journal_entry_id: UUID = Field(serialization_alias="journalEntryId")
    account_id: UUID = Field(serialization_alias="accountId")
    account_code: str = Field(serialization_alias="accountCode")
    account_name: str = Field(serialization_alias="accountName")
    order_id: UUID | None = Field(default=None, serialization_alias="orderId")
    line_index: int = Field(serialization_alias="lineIndex")
    direction: LedgerDirection
    amount_vnd: int = Field(serialization_alias="amountVnd")
    financial_category: FinancialCategory = Field(serialization_alias="financialCategory")
    memo: str | None = None


class FinancialJournalEntryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    tenant_id: UUID = Field(serialization_alias="tenantId")
    order_id: UUID | None = Field(default=None, serialization_alias="orderId")
    entry_number: str = Field(serialization_alias="entryNumber")
    operation_type: LedgerOperationType = Field(serialization_alias="operationType")
    business_reference: str = Field(serialization_alias="businessReference")
    verification_status: PaymentVerificationStatus = Field(serialization_alias="verificationStatus")
    currency: str
    total_debit_vnd: int = Field(serialization_alias="totalDebitVnd")
    total_credit_vnd: int = Field(serialization_alias="totalCreditVnd")
    description: str
    posted_by_user_id: UUID = Field(serialization_alias="postedByUserId")
    posted_at: datetime = Field(serialization_alias="postedAt")
    reversed_by_entry_id: UUID | None = Field(default=None, serialization_alias="reversedByEntryId")
    reverses_entry_id: UUID | None = Field(default=None, serialization_alias="reversesEntryId")
    lines: list[FinancialJournalLineResponse] = Field(default_factory=list)


class FinancialReversalResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    tenant_id: UUID = Field(serialization_alias="tenantId")
    original_entry_id: UUID = Field(serialization_alias="originalEntryId")
    reversal_entry_id: UUID = Field(serialization_alias="reversalEntryId")
    reason: str
    actor_user_id: UUID = Field(serialization_alias="actorUserId")
    created_at: datetime = Field(serialization_alias="createdAt")
    reversal_entry: FinancialJournalEntryResponse = Field(serialization_alias="reversalEntry")
