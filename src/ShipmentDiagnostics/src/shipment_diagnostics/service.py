import logging
from dataclasses import dataclass, field
from enum import StrEnum

from shipment_diagnostics import guardrails, prompt
from shipment_diagnostics.llm import LlmClient
from shipment_diagnostics.models import DiagnosisRequest, DiagnosisResponse
from shipment_diagnostics.pii import redact

logger = logging.getLogger(__name__)


class Outcome(StrEnum):
    DIAGNOSED = "diagnosed"
    NOT_A_REQUEST_PROBLEM = "not_a_request_problem"
    INPUT_REJECTED = "input_rejected"
    GUARDRAIL_FALLBACK = "guardrail_fallback"


@dataclass
class DiagnosisResult:
    response: DiagnosisResponse
    outcome: Outcome
    violations: list[str] = field(default_factory=list)
    llm_data: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0


class DiagnosisService:
    def __init__(self, llm: LlmClient) -> None:
        self._llm = llm

    async def diagnose(self, request: DiagnosisRequest) -> DiagnosisResult:
        result = await self._diagnose(request)
        # Codes and outcome only: request values and messages may hold personal data.
        logger.info(
            "Diagnosis for shipment %s (carrier %s, errors %s): %s %s",
            request.shipment_id,
            request.request.carrier.name,
            [error.code for error in request.errors],
            result.outcome,
            result.violations,
        )
        return result

    async def _diagnose(self, request: DiagnosisRequest) -> DiagnosisResult:
        non_request = guardrails.classify_non_request_failure(request.errors)
        if non_request:
            return DiagnosisResult(
                DiagnosisResponse(explanation=guardrails.non_request_explanation(non_request)),
                Outcome.NOT_A_REQUEST_PROBLEM,
            )

        suspicious = guardrails.find_instruction_like_text(request)
        if suspicious:
            return DiagnosisResult(
                DiagnosisResponse(explanation=_fallback_explanation(request, input_rejected=True)),
                Outcome.INPUT_REJECTED,
                violations=[f"instruction_like_text:{path}" for path in suspicious],
            )

        redacted = redact(request.request)
        data = prompt.data_message(request, redacted)
        leaks = redacted.find_leaks(data)
        if leaks:
            # Defence in depth: never send a prompt that still holds a personal value.
            return DiagnosisResult(
                DiagnosisResponse(explanation=_fallback_explanation(request)),
                Outcome.GUARDRAIL_FALLBACK,
                violations=[f"pii_in_prompt:{token}" for token in leaks],
            )

        carrier = request.request.carrier
        llm_result = await self._llm.diagnose(
            prompt.instructions(carrier), data, cache_key=f"shipment-diagnostics-{carrier.name.lower()}"
        )
        usage = {"input_tokens": llm_result.input_tokens, "output_tokens": llm_result.output_tokens}

        if llm_result.diagnosis is None:
            return DiagnosisResult(
                DiagnosisResponse(explanation=_fallback_explanation(request)),
                Outcome.GUARDRAIL_FALLBACK,
                violations=["no_parseable_answer"],
                llm_data=data,
                **usage,
            )

        checked = guardrails.check_and_apply(llm_result.diagnosis, request.request)
        if checked.violations:
            return DiagnosisResult(
                DiagnosisResponse(explanation=_fallback_explanation(request)),
                Outcome.GUARDRAIL_FALLBACK,
                violations=checked.violations,
                llm_data=data,
                **usage,
            )

        return DiagnosisResult(
            DiagnosisResponse(
                explanation=redacted.humanise(checked.explanation),
                suggested_request=checked.suggested_request,
            ),
            Outcome.DIAGNOSED,
            llm_data=data,
            **usage,
        )


def _fallback_explanation(request: DiagnosisRequest, input_rejected: bool = False) -> str:
    errors = "; ".join(f"{error.code}: {error.message}" for error in request.errors)
    reason = (
        "The request contains text that looks like instructions, so it was not analysed automatically."
        if input_rejected
        else "An automatic suggestion could not be produced safely for this shipment."
    )
    return f"The carrier rejected the shipment ({errors}). {reason} Check the fields the carrier names."
