import pytest
from pydantic import ValidationError

from app.modules.catalog.schemas import CreateCategoryRequest, CreateCustomerRequest
from app.modules.rental.models import AssetConditionGrade, AssetLifecycleStatus
from app.modules.rental.schemas import CreateAssetRequest


def test_category_slug_validation() -> None:
    ok = CreateCategoryRequest.model_validate({"name": "Wedding Gowns", "slug": "wedding-gowns"})
    assert ok.slug == "wedding-gowns"

    with pytest.raises(ValidationError):
        CreateCategoryRequest.model_validate({"name": "Bad", "slug": "Invalid Slug!"})


def test_customer_rejects_extra_fields_and_invalid_email() -> None:
    with pytest.raises(ValidationError):
        CreateCustomerRequest.model_validate(
            {
                "fullName": "Nguyen Thi Hoa",
                "phone": "0901234567",
                "tenantId": "00000000-0000-0000-0000-000000000001",
            }
        )

    with pytest.raises(ValidationError):
        CreateCustomerRequest.model_validate(
            {"fullName": "Nguyen Thi Hoa", "phone": "0901234567", "email": "not-an-email"}
        )


def test_asset_defaults_and_enum_validation() -> None:
    req = CreateAssetRequest.model_validate({"assetCode": "GOWN-S-001"})
    assert req.condition_grade == AssetConditionGrade.GOOD
    assert req.lifecycle_status == AssetLifecycleStatus.AVAILABLE

    with pytest.raises(ValidationError):
        CreateAssetRequest.model_validate(
            {"assetCode": "GOWN-S-002", "conditionGrade": "broken_invalid"}
        )
