"""Checks this service against the example bodies the .NET client is tested with (see contract/)."""

import json
from pathlib import Path

from fastapi.testclient import TestClient

from shipment_diagnostics.app import create_app
from shipment_diagnostics.llm import LlmDiagnosis, ProposedChange, ScriptedLlmClient
from shipment_diagnostics.models import FILL_IN, DiagnosisRequest
from shipment_diagnostics.service import DiagnosisService

CONTRACT_DIR = Path(__file__).resolve().parents[1] / "contract"


def _load(name: str) -> dict:
    return json.loads((CONTRACT_DIR / name).read_text(encoding="utf-8"))


def test_request_example_is_accepted():
    DiagnosisRequest.model_validate(_load("diagnosis-request.json"))


def test_answer_for_the_request_example_matches_the_response_example():
    expected = _load("diagnosis-response.json")
    answer = LlmDiagnosis(
        explanation=expected["explanation"],
        fixable=True,
        changes=[ProposedChange(path="shipTo.phone", value=FILL_IN, reason="Required.")],
    )
    client = TestClient(create_app(DiagnosisService(ScriptedLlmClient(lambda _i, _d: answer))))

    response = client.post("/diagnoses", json=_load("diagnosis-request.json"))

    assert response.status_code == 200
    assert response.json() == expected
