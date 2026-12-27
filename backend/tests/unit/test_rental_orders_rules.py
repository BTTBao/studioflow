import pytest

from app.core.errors import InvalidStateTransitionError
from app.modules.rental.models import RentalOrderItemStatus, RentalOrderStatus
from app.modules.rental.order_service import validate_order_status_transition


def test_order_status_enum_contains_no_pending_hold() -> None:
    values = {s.value for s in RentalOrderStatus}
    assert "pending_hold" not in values
    assert "partially_handed_over" not in values
    assert RentalOrderStatus.PARTIALLY_RETURNED.value in values
    assert RentalOrderItemStatus.CANCELLED.value in values


def test_order_status_transition_rules() -> None:
    validate_order_status_transition(RentalOrderStatus.DRAFT, RentalOrderStatus.CONFIRMED)
    validate_order_status_transition(RentalOrderStatus.DRAFT, RentalOrderStatus.CANCELLED)
    validate_order_status_transition(RentalOrderStatus.CONFIRMED, RentalOrderStatus.CHECKED_OUT)
    validate_order_status_transition(
        RentalOrderStatus.CHECKED_OUT, RentalOrderStatus.PARTIALLY_RETURNED
    )
    validate_order_status_transition(
        RentalOrderStatus.PARTIALLY_RETURNED, RentalOrderStatus.RETURNED
    )

    with pytest.raises(InvalidStateTransitionError):
        validate_order_status_transition(RentalOrderStatus.DRAFT, RentalOrderStatus.CHECKED_OUT)

    with pytest.raises(InvalidStateTransitionError):
        validate_order_status_transition(RentalOrderStatus.RETURNED, RentalOrderStatus.DRAFT)
