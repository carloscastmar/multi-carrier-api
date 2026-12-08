import logging

from fastapi import FastAPI, HTTPException

from shipment_diagnostics.config import Settings, create_llm_client
from shipment_diagnostics.llm import LlmUnavailableError
from shipment_diagnostics.models import DiagnosisRequest, DiagnosisResponse
from shipment_diagnostics.service import DiagnosisService

logger = logging.getLogger(__name__)


def create_app(service: DiagnosisService | None = None) -> FastAPI:
    # Without an injected service, configuration is read now so a bad setup fails at startup.
    service = service or DiagnosisService(create_llm_client(Settings.from_environment()))
    app = FastAPI(title="Shipment Diagnostics")

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/diagnoses", response_model=DiagnosisResponse, response_model_by_alias=True)
    async def diagnose(request: DiagnosisRequest) -> DiagnosisResponse:
        try:
            result = await service.diagnose(request)
        except LlmUnavailableError as error:
            logger.warning("LLM provider unavailable: %s", error)
            raise HTTPException(status_code=503, detail="The diagnostics model is unavailable.") from error
        return result.response

    return app
