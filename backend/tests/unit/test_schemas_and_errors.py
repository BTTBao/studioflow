from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.core.config import normalize_postgres_url
from app.core.errors import extract_pg_sqlstate
from app.modules.rental.schemas import CreateReservationRequest


@pytest.mark.parametrize(
    ("raw_url", "expected"),
    [
        (
            "postgresql://user:pass@localhost:5432/db",
            "postgresql+psycopg://user:pass@localhost:5432/db",
        ),
        (
            "postgres://user:pass@localhost:5432/db",
            "postgresql+psycopg://user:pass@localhost:5432/db",
        ),
        (
            "postgresql+psycopg2://user:pass@localhost:5432/db",
            "postgresql+psycopg://user:pass@localhost:5432/db",
        ),
        (
            "postgresql+psycopg://user:pass@localhost:5432/db",
            "postgresql+psycopg://user:pass@localhost:5432/db",
        ),
    ],
)
def test_normalize_postgres_url(raw_url: str, expected: str) -> None:
    assert normalize_postgres_url(raw_url) == expected


def test_create_reservation_request_valid_camel_case() -> None:
    tenant_id = uuid4()
    asset_id = uuid4()
    req = CreateReservationRequest.model_validate(
        {
            "tenantId": str(tenant_id),
            "assetId": str(asset_id),
            "startsAt": "2027-01-05T09:00:00+07:00",
            "endsAt": "2027-01-07T09:00:00+07:00",
        }
    )
    assert req.tenant_id == tenant_id
    assert req.asset_id == asset_id
    assert req.ends_at > req.starts_at


def test_create_reservation_request_rejects_invalid_range() -> None:
    now = datetime(2027, 1, 5, 9, 0, tzinfo=UTC)
    with pytest.raises(ValidationError):
        CreateReservationRequest.model_validate(
            {
                "tenantId": str(uuid4()),
                "assetId": str(uuid4()),
                "startsAt": now.isoformat(),
                "endsAt": now.isoformat(),
            }
        )

    with pytest.raises(ValidationError):
        CreateReservationRequest.model_validate(
            {
                "tenantId": str(uuid4()),
                "assetId": str(uuid4()),
                "startsAt": now.isoformat(),
                "endsAt": (now - timedelta(hours=1)).isoformat(),
            }
        )


def test_create_reservation_request_rejects_naive_datetime() -> None:
    with pytest.raises(ValidationError):
        CreateReservationRequest.model_validate(
            {
                "tenantId": str(uuid4()),
                "assetId": str(uuid4()),
                "startsAt": "2027-01-05T09:00:00",
                "endsAt": "2027-01-07T09:00:00",
            }
        )


def test_create_reservation_request_rejects_extra_fields() -> None:
    with pytest.raises(ValidationError):
        CreateReservationRequest.model_validate(
            {
                "tenantId": str(uuid4()),
                "assetId": str(uuid4()),
                "startsAt": "2027-01-05T09:00:00+07:00",
                "endsAt": "2027-01-07T09:00:00+07:00",
                "unexpectedField": "nope",
            }
        )


def test_extract_pg_sqlstate() -> None:
    assert extract_pg_sqlstate(None) is None
    assert extract_pg_sqlstate(SimpleNamespace(sqlstate="23P01")) == "23P01"  # type: ignore[arg-type]
    assert extract_pg_sqlstate(SimpleNamespace(pgcode="23503")) == "23503"  # type: ignore[arg-type]
    assert extract_pg_sqlstate(ValueError("plain")) is None
