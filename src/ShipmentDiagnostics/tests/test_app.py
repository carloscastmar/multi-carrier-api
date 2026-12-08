import pytest
from fastapi.testclient import TestClient

from shipment_diagnostics.app import create_app
from shipment_diagnostics.config import ConfigurationError, Settings
from shipment_diagnostics.llm import LlmDiagnosis, LlmUnavailableError, ScriptedLlmClient
from shipment_diagnostics.service import DiagnosisService


def client_for(script) -> TestClient:
    return TestClient(create_app(DiagnosisService(ScriptedLlmClient(script))))


def body(request_factory, **patch):
    return request_factory(patch).model_dump(mode="json", by_alias=True)


def test_health(request_factory):
    assert client_for(lambda _i, _d: None).get("/health").json() == {"status": "ok"}


def test_diagnosis_uses_camel_case(request_factory):
    answer = LlmDiagnosis(explanation="Use GA.", fixable=True, changes=[])
    response = client_for(lambda _i, _d: answer).post("/diagnoses", json=body(request_factory))

    assert response.status_code == 200
    assert response.json() == {"explanation": "Use GA.", "suggestedRequest": None}


def test_invalid_body_is_rejected(request_factory):
    data = body(request_factory)
    data["errors"] = []

    response = client_for(lambda _i, _d: None).post("/diagnoses", json=data)

    assert response.status_code == 422


def test_provider_failure_is_a_503(request_factory):
    def fail(_i, _d):
        raise LlmUnavailableError("RateLimitError")

    response = client_for(fail).post("/diagnoses", json=body(request_factory))

    assert response.status_code == 503


def test_missing_configuration_fails_at_startup(monkeypatch):
    for name in ("LLM_PROVIDER", "LLM_MODEL", "LLM_API_KEY"):
        monkeypatch.delenv(name, raising=False)

    with pytest.raises(ConfigurationError, match="LLM_PROVIDER, LLM_MODEL, LLM_API_KEY"):
        create_app()


def test_unknown_provider_is_rejected(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "other")
    monkeypatch.setenv("LLM_MODEL", "m")
    monkeypatch.setenv("LLM_API_KEY", "k")

    with pytest.raises(ConfigurationError, match="must be one of"):
        Settings.from_environment()
