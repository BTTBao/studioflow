import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.errors import LedgerUnbalancedError
from app.modules.finance.ledger_schemas import JournalLineInput, PostJournalEntryRequest
from app.modules.finance.ledger_service import (
    BalancedLineSpec,
    validate_balanced_lines,
    validate_vnd_amount,
)
from app.modules.finance.models import (
    FinancialAccountCode,
    FinancialCategory,
    LedgerDirection,
    LedgerOperationType,
)


def test_validate_vnd_amount_rejects_floats_booleans_and_non_positive() -> None:
    assert validate_vnd_amount(500_000) == 500_000
    for bad in (0, -100, 100.0, 99.5, True, False, "500000"):
        with pytest.raises(LedgerUnbalancedError):
            validate_vnd_amount(bad)


def test_validate_balanced_lines_requires_exact_balance_and_minimum_two_lines() -> None:
    debit, credit = validate_balanced_lines(
        [
            BalancedLineSpec(
                account_code=FinancialAccountCode.CASH_CLEARING,
                direction=LedgerDirection.DEBIT,
                amount_vnd=1_500_000,
                financial_category=FinancialCategory.SECURITY_DEPOSIT,
            ),
            BalancedLineSpec(
                account_code=FinancialAccountCode.LIABILITY_SECURITY_DEPOSIT,
                direction=LedgerDirection.CREDIT,
                amount_vnd=1_500_000,
                financial_category=FinancialCategory.SECURITY_DEPOSIT,
            ),
        ]
    )
    assert debit == 1_500_000
    assert credit == 1_500_000

    with pytest.raises(LedgerUnbalancedError):
        validate_balanced_lines(
            [
                BalancedLineSpec(
                    account_code=FinancialAccountCode.CASH_CLEARING,
                    direction=LedgerDirection.DEBIT,
                    amount_vnd=1_500_000,
                    financial_category=FinancialCategory.SECURITY_DEPOSIT,
                )
            ]
        )

    with pytest.raises(LedgerUnbalancedError):
        validate_balanced_lines(
            [
                BalancedLineSpec(
                    account_code=FinancialAccountCode.CASH_CLEARING,
                    direction=LedgerDirection.DEBIT,
                    amount_vnd=1_500_000,
                    financial_category=FinancialCategory.SECURITY_DEPOSIT,
                ),
                BalancedLineSpec(
                    account_code=FinancialAccountCode.LIABILITY_SECURITY_DEPOSIT,
                    direction=LedgerDirection.CREDIT,
                    amount_vnd=1_499_999,
                    financial_category=FinancialCategory.SECURITY_DEPOSIT,
                ),
            ]
        )


def test_journal_line_schema_strictly_rejects_float_amounts() -> None:
    with pytest.raises(ValidationError):
        JournalLineInput.model_validate(
            {
                "accountCode": FinancialAccountCode.CASH_CLEARING.value,
                "direction": LedgerDirection.DEBIT.value,
                "amountVnd": 100000.0,
                "financialCategory": FinancialCategory.RESERVATION_DEPOSIT.value,
            }
        )

    valid = PostJournalEntryRequest.model_validate(
        {
            "operationType": LedgerOperationType.RECORD_RESERVATION_DEPOSIT_RECEIPT.value,
            "businessReference": "ORD-001",
            "description": "Reservation deposit recorded manually",
            "lines": [
                {
                    "accountCode": FinancialAccountCode.CASH_CLEARING.value,
                    "direction": LedgerDirection.DEBIT.value,
                    "amountVnd": 300000,
                    "financialCategory": FinancialCategory.RESERVATION_DEPOSIT.value,
                },
                {
                    "accountCode": FinancialAccountCode.LIABILITY_RESERVATION_DEPOSIT.value,
                    "direction": LedgerDirection.CREDIT.value,
                    "amountVnd": 300000,
                    "financialCategory": FinancialCategory.RESERVATION_DEPOSIT.value,
                },
            ],
        }
    )
    assert valid.lines[0].amount_vnd == 300_000


def test_finance_sandbox_gate_fails_closed_in_staging_and_production() -> None:
    assert Settings().is_finance_sandbox_allowed is False
    assert (
        Settings(
            APP_ENV="development",
            FINANCE_MANUAL_SETTLEMENT_SANDBOX_ENABLED=True,
        ).is_finance_sandbox_allowed
        is True
    )
    assert (
        Settings(
            APP_ENV="test",
            FINANCE_MANUAL_SETTLEMENT_SANDBOX_ENABLED=True,
        ).is_finance_sandbox_allowed
        is True
    )
    assert (
        Settings(
            APP_ENV="staging",
            FINANCE_MANUAL_SETTLEMENT_SANDBOX_ENABLED=True,
        ).is_finance_sandbox_allowed
        is False
    )
    assert (
        Settings(
            APP_ENV="production",
            FINANCE_MANUAL_SETTLEMENT_SANDBOX_ENABLED=True,
        ).is_finance_sandbox_allowed
        is False
    )
