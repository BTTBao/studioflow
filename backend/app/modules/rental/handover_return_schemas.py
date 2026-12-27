from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from app.modules.rental.custody_schemas import (
    CustodyEventResponse,
    IncidentResponse,
    OperationalBlockResponse,
)
from app.modules.rental.order_schemas import RentalOrderResponse

ReturnInspectionCondition = Literal["excellent", "good", "fair", "damaged", "lost"]


class WholeOrderHandoverRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    occurred_at: AwareDatetime | None = Field(default=None, alias="occurredAt")
    notes: str | None = Field(default=None, max_length=2000)
    idempotency_key: str | None = Field(
        default=None, alias="idempotencyKey", min_length=1, max_length=128
    )


class WholeOrderHandoverResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    order: RentalOrderResponse
    custody_events: list[CustodyEventResponse] = Field(serialization_alias="custodyEvents")


class OrderReturnItemInput(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    order_item_id: UUID = Field(alias="orderItemId")
    inspection_condition: ReturnInspectionCondition = Field(alias="inspectionCondition")
    inspection_notes: str = Field(alias="inspectionNotes", min_length=1, max_length=2000)
    evidence_reference: str | None = Field(default=None, alias="evidenceReference", max_length=500)


class OrderReturnRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    returned_at: AwareDatetime | None = Field(default=None, alias="returnedAt")
    cleaning_duration_hours: int = Field(default=24, alias="cleaningDurationHours", ge=1, le=336)
    idempotency_key: str | None = Field(
        default=None, alias="idempotencyKey", min_length=1, max_length=128
    )
    items: list[OrderReturnItemInput] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def no_duplicate_order_items(self) -> "OrderReturnRequest":
        ids = [i.order_item_id for i in self.items]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate orderItemId values in return request are not permitted.")
        return self


class OrderReturnItemOutcome(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    order_item_id: UUID = Field(serialization_alias="orderItemId")
    asset_id: UUID = Field(serialization_alias="assetId")
    asset_code: str = Field(serialization_alias="assetCode")
    inspection_condition: ReturnInspectionCondition = Field(alias="inspectionCondition")
    custody_event: CustodyEventResponse = Field(serialization_alias="custodyEvent")
    cleaning_block: OperationalBlockResponse | None = Field(
        default=None, serialization_alias="cleaningBlock"
    )
    incidents: list[IncidentResponse] = Field(default_factory=list)
    affected_future_reservation_ids: list[UUID] = Field(
        default_factory=list,
        serialization_alias="affectedFutureReservationIds",
    )


class OrderReturnResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    order: RentalOrderResponse
    outstanding_item_count: int = Field(serialization_alias="outstandingItemCount")
    returned_items: list[OrderReturnItemOutcome] = Field(serialization_alias="returnedItems")
    affected_future_reservation_ids: list[UUID] = Field(
        default_factory=list,
        serialization_alias="affectedFutureReservationIds",
    )
