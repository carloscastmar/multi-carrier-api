import re
from pathlib import Path

import pytest
from pydantic import ValidationError

from shipment_diagnostics.models import FieldLengths, ShipmentRequest

CSHARP_FIELD_LENGTHS = Path(__file__).resolve().parents[3] / "src/Domain/Constants/ShipmentFieldLengths.cs"

# C# constants with no counterpart here: the service never sees these fields.
_NOT_USED = {"TrackingNumber", "CarrierReference"}


def _snake_upper(name: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", "_", name).upper()


def test_field_lengths_match_the_domain_constants():
    source = CSHARP_FIELD_LENGTHS.read_text(encoding="utf-8")
    constants = dict(re.findall(r"public const int (\w+) = (\d+);", source))
    assert constants, "no constants found; did ShipmentFieldLengths.cs move?"

    for name, value in constants.items():
        if name in _NOT_USED:
            continue
        assert getattr(FieldLengths, _snake_upper(name)) == int(value), name


def test_valid_request_round_trips_with_camel_case(request_factory):
    shipment = request_factory().request
    data = shipment.model_dump(mode="json", by_alias=True)

    assert data["shipTo"]["postalCode"] == "30301"
    assert ShipmentRequest.model_validate(data) == shipment


@pytest.mark.parametrize(
    ("path", "value"),
    [
        ("shipTo.name", "   "),
        ("shipTo.countryCode", "USA"),
        ("shipTo.phone", "1" * 21),
        ("serviceLevel", "x" * 51),
    ],
)
def test_invalid_values_are_rejected(request_factory, path, value):
    data = request_factory().request.model_dump(mode="json", by_alias=True)
    side, _, name = path.partition(".")
    if name:
        data[side][name] = value
    else:
        data[side] = value

    with pytest.raises(ValidationError):
        ShipmentRequest.model_validate(data)


def test_unknown_fields_are_rejected(request_factory):
    data = request_factory().request.model_dump(mode="json", by_alias=True)
    data["accountNumber"] = "123"

    with pytest.raises(ValidationError):
        ShipmentRequest.model_validate(data)
