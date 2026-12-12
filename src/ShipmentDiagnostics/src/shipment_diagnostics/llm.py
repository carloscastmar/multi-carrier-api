"""The only place that talks to an LLM provider.

The model never writes a whole request. It returns an explanation and a short
list of field changes, which `guardrails` checks before anything is applied.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal, Protocol

import openai
from pydantic import BaseModel, Field

EditablePath = Literal[
    "serviceLevel",
    "shipFrom.name",
    "shipFrom.street1",
    "shipFrom.street2",
    "shipFrom.phone",
    "shipFrom.city",
    "shipFrom.state",
    "shipFrom.postalCode",
    "shipFrom.countryCode",
    "shipTo.name",
    "shipTo.street1",
    "shipTo.street2",
    "shipTo.phone",
    "shipTo.city",
    "shipTo.state",
    "shipTo.postalCode",
    "shipTo.countryCode",
]


class ProposedChange(BaseModel):
    path: EditablePath
    value: str | None = Field(description="New value, '<FILL_IN>' for a value only the user knows, or null.")
    reason: str


class LlmDiagnosis(BaseModel):
    explanation: str = Field(description="Plain-language explanation for the person who sent the shipment.")
    fixable: bool = Field(description="True only if changing the listed request fields can fix the failure.")
    changes: list[ProposedChange]


@dataclass
class LlmResult:
    diagnosis: LlmDiagnosis | None
    input_tokens: int = 0
    output_tokens: int = 0


class LlmUnavailableError(Exception):
    """The provider could not be reached or failed; the caller should answer 503."""

    def __init__(self, reason: str, misconfigured: bool = False) -> None:
        super().__init__(reason)
        # True when the provider rejected our setup (key, access, model), which retrying will not fix.
        self.misconfigured = misconfigured


class LlmClient(Protocol):
    async def diagnose(self, instructions: str, data: str, cache_key: str) -> LlmResult: ...


class OpenAiLlmClient:
    def __init__(self, api_key: str, model: str, timeout_seconds: float = 30.0) -> None:
        self._client = openai.AsyncOpenAI(api_key=api_key, timeout=timeout_seconds)
        self._model = model

    async def diagnose(self, instructions: str, data: str, cache_key: str) -> LlmResult:
        try:
            response = await self._client.responses.parse(
                model=self._model,
                instructions=instructions,
                input=data,
                text_format=LlmDiagnosis,
                max_output_tokens=4000,
                prompt_cache_key=cache_key,
                # Shipment data must not be kept by the provider for later retrieval.
                store=False,
            )
        except (openai.LengthFinishReasonError, openai.ContentFilterFinishReasonError):
            return LlmResult(diagnosis=None)
        except (openai.AuthenticationError, openai.PermissionDeniedError, openai.NotFoundError) as error:
            raise LlmUnavailableError(type(error).__name__, misconfigured=True) from error
        except openai.APIError as error:
            raise LlmUnavailableError(type(error).__name__) from error

        usage = response.usage
        return LlmResult(
            # None when the model refused or returned nothing parseable.
            diagnosis=response.output_parsed,
            input_tokens=usage.input_tokens if usage else 0,
            output_tokens=usage.output_tokens if usage else 0,
        )


class ScriptedLlmClient:
    """Test and offline-eval double: answers with whatever the script returns."""

    def __init__(self, script: Callable[[str, str], LlmDiagnosis | None]) -> None:
        self._script = script
        self.calls: list[tuple[str, str]] = []

    async def diagnose(self, instructions: str, data: str, cache_key: str) -> LlmResult:
        self.calls.append((instructions, data))
        return LlmResult(diagnosis=self._script(instructions, data))
