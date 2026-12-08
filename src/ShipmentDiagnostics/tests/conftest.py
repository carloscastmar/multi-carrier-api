import copy
from typing import Any

import pytest

from evals.cases import BASE_REQUEST
from shipment_diagnostics.models import DiagnosisRequest


def make_request(patch: dict[str, Any] | None = None, errors: list[dict[str, Any]] | None = None) -> DiagnosisRequest:
    shipment = copy.deepcopy(BASE_REQUEST)
    shipment["carrier"] = 2
    for path, value in (patch or {}).items():
        side, _, name = path.partition(".")
        if name:
            shipment[side][name] = value
        else:
            shipment[side] = value
    return DiagnosisRequest.model_validate(
        {
            "shipmentId": 7,
            "request": shipment,
            "failureReason": "FedEx rejected the shipment.",
            "errors": errors or [{"code": "RECIPIENTS.CONTACT.PHONENUMBER.REQUIRED", "message": "Phone required."}],
        }
    )


@pytest.fixture
def request_factory():
    return make_request
