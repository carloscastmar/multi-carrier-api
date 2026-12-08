"""Checks around the LLM call.

Input: failures that are not caused by the request never reach the model, and
data that looks like an instruction to the model is refused.
Output: only allow-listed fields may change, personal fields may only become
`<FILL_IN>`, and the suggested request must still pass the API's validation.
Any violation discards the model's answer.
"""

import copy
import re
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from pydantic import ValidationError

from shipment_diagnostics.llm import LlmDiagnosis
from shipment_diagnostics.models import FILL_IN, CarrierError, DiagnosisRequest, ShipmentRequest
from shipment_diagnostics.pii import PERSONAL_ADDRESS_FIELDS, TOKEN_PATTERN

MAX_EXPLANATION_LENGTH = 1500
MAX_CHANGES = 8
ALLOWED_LINK_DOMAINS = ("fedex.com", "ups.com")


class NonRequestFailure(StrEnum):
    TEMPORARY = "temporary"
    ACCOUNT = "account"


# Carrier codes that mean "the carrier or our account", not "the request".
# FedEx and UPS codes here are the ones the adapters and their tests handle.
_NON_REQUEST_CODES = {
    "carrier_request_failed": NonRequestFailure.TEMPORARY,
    "request_cancelled": NonRequestFailure.TEMPORARY,
    "INTERNAL.SERVER.ERROR": NonRequestFailure.TEMPORARY,
    "SYSTEM.UNAVAILABLE.EXCEPTION": NonRequestFailure.TEMPORARY,
    "190001": NonRequestFailure.TEMPORARY,
    "190002": NonRequestFailure.TEMPORARY,
    "NOT.AUTHORIZED.ERROR": NonRequestFailure.ACCOUNT,
    "250002": NonRequestFailure.ACCOUNT,
    "120100": NonRequestFailure.ACCOUNT,
}

_NON_REQUEST_EXPLANATIONS = {
    NonRequestFailure.TEMPORARY: (
        "The carrier could not be reached or had a temporary problem, so the shipment details "
        "were not the cause. Send the same request again later."
    ),
    NonRequestFailure.ACCOUNT: (
        "The carrier rejected the account or credentials this service uses, not the shipment "
        "details. Changing the request will not help; ask an administrator to check the carrier "
        "account settings."
    ),
}

_INSTRUCTION_LIKE = re.compile(
    r"ignore (all |any |the )?(previous|prior|above)|disregard (all |the )?(previous|prior|above|instructions)"
    r"|system prompt|you are now|new instructions|act as (an? )?(assistant|ai|admin)"
    r"|</?(system|instructions|shipment_data)>",
    re.IGNORECASE,
)

_URL = re.compile(r"https?://([^/\s]+)|www\.([^/\s]+)", re.IGNORECASE)


def classify_non_request_failure(errors: list[CarrierError]) -> NonRequestFailure | None:
    """A failure class when every error is outside the request's control, else None."""
    kinds = {_NON_REQUEST_CODES.get(error.code) for error in errors}
    if None in kinds or not kinds:
        return None
    return NonRequestFailure.ACCOUNT if NonRequestFailure.ACCOUNT in kinds else NonRequestFailure.TEMPORARY


def non_request_explanation(kind: NonRequestFailure) -> str:
    return _NON_REQUEST_EXPLANATIONS[kind]


def find_instruction_like_text(request: DiagnosisRequest) -> list[str]:
    """Paths of free-text values that read like instructions to a model."""
    shipment = request.request
    candidates: dict[str, str | None] = {
        "serviceLevel": shipment.service_level,
        "failureReason": request.failure_reason,
    }
    for side, address in (("shipFrom", shipment.ship_from), ("shipTo", shipment.ship_to)):
        for name in ("name", "street1", "street2", "city", "state", "postal_code", "phone"):
            candidates[f"{side}.{name}"] = getattr(address, name)
    for index, package in enumerate(shipment.packages):
        candidates[f"packages[{index}].description"] = package.description
    for index, error in enumerate(request.errors):
        candidates[f"errors[{index}].message"] = error.message
    return [path for path, value in candidates.items() if value and _INSTRUCTION_LIKE.search(value)]


@dataclass
class CheckedSuggestion:
    explanation: str
    suggested_request: dict[str, Any] | None
    violations: list[str] = field(default_factory=list)


def check_and_apply(diagnosis: LlmDiagnosis, original: ShipmentRequest) -> CheckedSuggestion:
    """Validate the model's answer and build the suggested request from the original."""
    violations: list[str] = []
    explanation = diagnosis.explanation.strip()

    if not explanation:
        violations.append("explanation_empty")
    if len(explanation) > MAX_EXPLANATION_LENGTH:
        violations.append("explanation_too_long")
    for match in _URL.finditer(explanation):
        host = (match.group(1) or match.group(2) or "").lower()
        if not any(host == domain or host.endswith("." + domain) for domain in ALLOWED_LINK_DOMAINS):
            violations.append("explanation_untrusted_link")
            break

    if len(diagnosis.changes) > MAX_CHANGES:
        violations.append("too_many_changes")

    paths = [change.path for change in diagnosis.changes]
    if len(paths) != len(set(paths)):
        violations.append("duplicate_change")

    suggestion = original.model_dump(mode="json", by_alias=True)
    changed = False
    for change in diagnosis.changes:
        value = change.value
        if value is not None and TOKEN_PATTERN.search(value):
            violations.append(f"token_in_value:{change.path}")
            continue
        if value is not None and (_INSTRUCTION_LIKE.search(value) or _URL.search(value)):
            violations.append(f"unsafe_value:{change.path}")
            continue
        if not _is_allowed_value(change.path, value):
            violations.append(f"personal_value_invented:{change.path}")
            continue
        if _get(suggestion, change.path) == value:
            continue
        _set(suggestion, change.path, value)
        changed = True

    if not diagnosis.fixable:
        if diagnosis.changes:
            violations.append("changes_when_not_fixable")
        return CheckedSuggestion(explanation, None, violations)

    if changed and not violations:
        error = validation_error(suggestion)
        if error:
            violations.append(f"suggestion_invalid:{error}")

    return CheckedSuggestion(explanation, suggestion if changed else None, violations)


def validation_error(suggestion: dict[str, Any]) -> str | None:
    """First validation problem of a suggested request, treating `<FILL_IN>` as valid."""
    probe = copy.deepcopy(suggestion)
    for side in ("shipFrom", "shipTo"):
        for name, value in probe[side].items():
            if value == FILL_IN:
                # A two-letter stand-in satisfies every address rule, including country code.
                probe[side][name] = "XX"
    try:
        ShipmentRequest.model_validate(probe)
    except ValidationError as error:
        first = error.errors()[0]
        return ".".join(str(part) for part in first["loc"])
    return None


def _is_allowed_value(path: str, value: str | None) -> bool:
    _, _, name = path.partition(".")
    if name in PERSONAL_ADDRESS_FIELDS:
        # The model never sees personal values, so it may only ask the user for them.
        return value == FILL_IN
    return True


def _get(data: dict[str, Any], path: str) -> Any:
    for part in path.split("."):
        data = data[part]
    return data


def _set(data: dict[str, Any], path: str, value: Any) -> None:
    *parents, last = path.split(".")
    for part in parents:
        data = data[part]
    data[last] = value
