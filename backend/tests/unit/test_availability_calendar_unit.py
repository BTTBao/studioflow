from datetime import UTC, datetime, timedelta

import pytest

from app.core.errors import InvalidReservationRangeError
from app.modules.rental.availability_service import (
    MAX_CALENDAR_WINDOW_DAYS,
    intervals_overlap,
    validate_calendar_window,
)


def test_half_open_intervals_overlap_and_adjacency() -> None:
    t0 = datetime(2027, 5, 1, 9, 0, tzinfo=UTC)
    t1 = datetime(2027, 5, 3, 9, 0, tzinfo=UTC)
    t2 = datetime(2027, 5, 5, 9, 0, tzinfo=UTC)

    # Adjacent [t0, t1) and [t1, t2) do NOT overlap
    assert intervals_overlap(t0, t1, t1, t2) is False
    assert intervals_overlap(t1, t2, t0, t1) is False

    # Partial overlap
    assert intervals_overlap(t0, t2, t1, t2 + timedelta(hours=1)) is True

    # Open-ended interval [t1, +inf) overlaps [t0, t2) and anything after t1
    assert intervals_overlap(t1, None, t0, t2) is True
    assert intervals_overlap(t1, None, t0, t1) is False


def test_calendar_window_validation() -> None:
    start = datetime(2027, 5, 1, 0, 0, tzinfo=UTC)

    # Valid range
    validate_calendar_window(start, start + timedelta(days=30))

    # Equal / inverted range rejected
    with pytest.raises(InvalidReservationRangeError):
        validate_calendar_window(start, start)
    with pytest.raises(InvalidReservationRangeError):
        validate_calendar_window(start, start - timedelta(hours=1))

    # Exceeding max range rejected
    with pytest.raises(InvalidReservationRangeError):
        validate_calendar_window(start, start + timedelta(days=MAX_CALENDAR_WINDOW_DAYS + 1))
