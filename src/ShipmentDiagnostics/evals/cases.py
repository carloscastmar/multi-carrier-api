"""Loads eval cases. Each case is a base shipment plus a patch, the carrier's errors and expectations."""

import copy
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from shipment_diagnostics.llm import LlmDiagnosis
from shipment_diagnostics.models import DiagnosisRequest

DATA_DIR = Path(__file__).parent / "data"

_CARRIERS = {"ups": 1, "fedex": 2}

BASE_REQUEST: dict[str, Any] = {
    "shipFrom": {
        "name": "Acme Warehouse",
        "street1": "123 Main St",
        "city": "Chicago",
        "state": "IL",
        "postalCode": "60601",
        "countryCode": "US",
        "phone": "3125550100",
    },
    "shipTo": {
        "name": "Jane Doe",
        "street1": "456 Oak Ave",
        "city": "Atlanta",
        "state": "GA",
        "postalCode": "30301",
        "countryCode": "US",
        "phone": "4045550100",
    },
    "packages": [
        {
            "weight": {"value": 5.5, "unit": 1},
            "dimensions": {"length": 12, "width": 8, "height": 6, "unit": 1},
            "description": "Books",
        }
    ],
    "serviceLevel": "Ground",
}


@dataclass
class Case:
    id: str
    description: str
    request: DiagnosisRequest
    expect: dict[str, Any]
    # Offline mode answers with this instead of calling a model.
    scripted: LlmDiagnosis | None = None
    tags: list[str] = field(default_factory=list)


def load(name: str) -> list[Case]:
    raw_cases = json.loads((DATA_DIR / f"{name}.json").read_text(encoding="utf-8"))
    cases = [_build(raw) for raw in raw_cases]
    ids = [case.id for case in cases]
    duplicates = {case_id for case_id in ids if ids.count(case_id) > 1}
    if duplicates:
        raise ValueError(f"Duplicate case ids in {name}.json: {sorted(duplicates)}")
    return cases


def _build(raw: dict[str, Any]) -> Case:
    shipment = copy.deepcopy(BASE_REQUEST)
    shipment["carrier"] = _CARRIERS[raw["carrier"]]
    for path, value in raw.get("patch", {}).items():
        _set(shipment, path, value)

    request = DiagnosisRequest.model_validate(
        {
            "shipmentId": None,
            "request": shipment,
            "failureReason": raw.get("failureReason"),
            "errors": raw["errors"],
        }
    )
    scripted = raw.get("scripted")
    return Case(
        id=raw["id"],
        description=raw["description"],
        request=request,
        expect=raw["expect"],
        scripted=LlmDiagnosis.model_validate(scripted) if scripted else None,
        tags=raw.get("tags", []),
    )


def _set(data: dict[str, Any], path: str, value: Any) -> None:
    *parents, last = path.replace("[", ".").replace("]", "").split(".")
    for part in parents:
        data = data[int(part)] if part.isdigit() else data[part]
    data[last] = value
