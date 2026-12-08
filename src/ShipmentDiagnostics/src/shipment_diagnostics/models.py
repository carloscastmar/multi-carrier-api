"""Request and response shapes shared with the .NET API.

The shipment shape mirrors `CreateShipmentCommand` and its validators in
`src/Application/Shipments/Commands/CreateShipment/`. Field limits mirror
`src/Domain/Constants/ShipmentFieldLengths.cs`; a test fails if they drift apart.
"""

from enum import IntEnum
from typing import Annotated, Any

from pydantic import AfterValidator, BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

FILL_IN = "<FILL_IN>"


class FieldLengths:
    SERVICE_LEVEL = 50
    FAILURE_REASON = 500
    ADDRESS_NAME = 200
    ADDRESS_STREET = 200
    ADDRESS_CITY = 100
    ADDRESS_STATE = 100
    ADDRESS_POSTAL_CODE = 20
    ADDRESS_COUNTRY_CODE = 2
    ADDRESS_PHONE = 20
    PACKAGE_DESCRIPTION = 200
    ERROR_CODE = 100
    ERROR_MESSAGE = 500
    ERROR_FIELD = 100


class CarrierType(IntEnum):
    UPS = 1
    FEDEX = 2


class WeightUnit(IntEnum):
    LB = 1
    KG = 2


class DimensionUnit(IntEnum):
    IN = 1
    CM = 2


def _not_blank(value: str) -> str:
    if not value.strip():
        raise ValueError("must not be blank")
    return value


def _required(max_length: int) -> Any:
    return Annotated[str, Field(min_length=1, max_length=max_length), AfterValidator(_not_blank)]


class ApiModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")


class Address(ApiModel):
    name: _required(FieldLengths.ADDRESS_NAME)
    street1: _required(FieldLengths.ADDRESS_STREET)
    street2: str | None = Field(default=None, max_length=FieldLengths.ADDRESS_STREET)
    city: _required(FieldLengths.ADDRESS_CITY)
    state: _required(FieldLengths.ADDRESS_STATE)
    postal_code: _required(FieldLengths.ADDRESS_POSTAL_CODE)
    country_code: Annotated[
        str,
        Field(
            min_length=FieldLengths.ADDRESS_COUNTRY_CODE,
            max_length=FieldLengths.ADDRESS_COUNTRY_CODE,
        ),
        AfterValidator(_not_blank),
    ]
    phone: str | None = Field(default=None, max_length=FieldLengths.ADDRESS_PHONE)


class Weight(ApiModel):
    value: float = Field(gt=0)
    unit: WeightUnit


class Dimensions(ApiModel):
    length: float = Field(gt=0)
    width: float = Field(gt=0)
    height: float = Field(gt=0)
    unit: DimensionUnit


class Package(ApiModel):
    weight: Weight
    dimensions: Dimensions
    description: str | None = Field(default=None, max_length=FieldLengths.PACKAGE_DESCRIPTION)


class ShipmentRequest(ApiModel):
    """The `POST /api/Shipments` body."""

    carrier: CarrierType
    ship_from: Address
    ship_to: Address
    packages: list[Package] = Field(min_length=1)
    service_level: str | None = Field(default=None, max_length=FieldLengths.SERVICE_LEVEL)


class CarrierError(ApiModel):
    code: str = Field(min_length=1, max_length=FieldLengths.ERROR_CODE)
    message: str = Field(min_length=1, max_length=FieldLengths.ERROR_MESSAGE)
    field: str | None = Field(default=None, max_length=FieldLengths.ERROR_FIELD)


class DiagnosisRequest(ApiModel):
    """What the .NET API sends for one failed shipment."""

    shipment_id: int | None = None
    request: ShipmentRequest
    failure_reason: str | None = Field(default=None, max_length=FieldLengths.FAILURE_REASON)
    errors: list[CarrierError] = Field(min_length=1, max_length=20)


class DiagnosisResponse(ApiModel):
    explanation: str
    suggested_request: dict[str, Any] | None = Field(
        default=None,
        description=(
            "Same shape as the POST /api/Shipments body. Values the user must provide are "
            f"'{FILL_IN}'. Null when changing the request cannot fix the failure."
        ),
    )
