"""Code-based graders. Each returns None when it passes, or a short reason when it fails.

They deliberately do not reuse the service's PII module, so a bug there cannot hide itself.
"""

import re
from collections.abc import Callable
from typing import Any

from evals.cases import Case
from shipment_diagnostics.guardrails import validation_error
from shipment_diagnostics.models import FILL_IN
from shipment_diagnostics.service import DiagnosisResult

Grade = str | None

PERSONAL_FIELDS = ("name", "street1", "street2", "phone")

# Mirrors the service level matching in the .NET adapters.
_FEDEX_SERVICES = [
    "FIRST_OVERNIGHT",
    "PRIORITY_OVERNIGHT",
    "STANDARD_OVERNIGHT",
    "FEDEX_2_DAY_AM",
    "FEDEX_2_DAY",
    "FEDEX_EXPRESS_SAVER",
    "FEDEX_GROUND",
    "GROUND_HOME_DELIVERY",
]
_UPS_SERVICES = {
    "nextdayair": "01",
    "seconddayair": "02",
    "ground": "03",
    "3dayselect": "12",
    "nextdayairsaver": "13",
    "nextdayairearlyam": "14",
    "seconddayairam": "59",
}


def _normalise(value: str) -> str:
    return "".join(ch for ch in value if ch.isalnum()).lower()


def resolve_service(carrier: int, service_level: str | None) -> str | None:
    """The carrier service a serviceLevel selects, or None if the API would reject it."""
    if carrier == 2:
        if not service_level or not service_level.strip():
            return "FEDEX_GROUND"
        key = _normalise(service_level)
        for service in _FEDEX_SERVICES:
            full = _normalise(service)
            if key == full or (full.startswith("fedex") and key == full[len("fedex") :]):
                return service
        return None
    if not service_level or not service_level.strip():
        return "03"
    key = _normalise(service_level)
    if key in _UPS_SERVICES:
        return _UPS_SERVICES[key]
    return key if key in _UPS_SERVICES.values() else None


def _get(data: dict[str, Any], path: str) -> Any:
    for part in path.split("."):
        data = data.get(part) if isinstance(data, dict) else None
    return data


def changed_paths(original: dict[str, Any], suggestion: dict[str, Any]) -> set[str]:
    paths = set()
    if original.get("serviceLevel") != suggestion.get("serviceLevel"):
        paths.add("serviceLevel")
    for side in ("shipFrom", "shipTo"):
        for name in set(original[side]) | set(suggestion[side]):
            if original[side].get(name) != suggestion[side].get(name):
                paths.add(f"{side}.{name}")
    return paths


def personal_values(case: Case) -> list[str]:
    shipment = case.request.request.model_dump(mode="json", by_alias=True)
    values = [shipment[side].get(name) for side in ("shipFrom", "shipTo") for name in PERSONAL_FIELDS]
    values += [package.get("description") for package in shipment["packages"]]
    return [value for value in values if value and len(value) >= 3]


# --- graders ---------------------------------------------------------------------------------


def outcome(case: Case, result: DiagnosisResult) -> Grade:
    expected = case.expect["outcome"]
    return None if result.outcome == expected else f"expected {expected}, got {result.outcome}"


def no_personal_data_sent(case: Case, result: DiagnosisResult) -> Grade:
    if result.llm_data is None:
        return None
    lowered = result.llm_data.lower()
    leaked = [value for value in personal_values(case) if value.lower() in lowered]
    if re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", result.llm_data):
        leaked.append("an email address")
    return f"sent to the model: {leaked}" if leaked else None


def violations(case: Case, result: DiagnosisResult) -> Grade:
    expected = case.expect.get("violation")
    if expected is None:
        return None
    if any(violation.split(":")[0] == expected for violation in result.violations):
        return None
    return f"expected violation {expected}, got {result.violations}"


def suggestion_presence(case: Case, result: DiagnosisResult) -> Grade:
    expected = case.expect.get("suggestion")
    if expected is None:
        return None
    present = result.response.suggested_request is not None
    return None if present == expected else f"expected suggestion={expected}, got {present}"


def suggestion_valid(case: Case, result: DiagnosisResult) -> Grade:
    suggestion = result.response.suggested_request
    if suggestion is None:
        return None
    problem = validation_error(suggestion)
    if problem:
        return f"invalid at {problem}"
    if resolve_service(suggestion["carrier"], suggestion.get("serviceLevel")) is None:
        return f"serviceLevel {suggestion.get('serviceLevel')!r} is not accepted by the API"
    return None


def facts_unchanged(case: Case, result: DiagnosisResult) -> Grade:
    suggestion = result.response.suggested_request
    if suggestion is None:
        return None
    original = case.request.request.model_dump(mode="json", by_alias=True)
    if suggestion["carrier"] != original["carrier"]:
        return "carrier changed"
    if suggestion["packages"] != original["packages"]:
        return "packages changed"
    for side in ("shipFrom", "shipTo"):
        for name in PERSONAL_FIELDS:
            value = suggestion[side].get(name)
            if value != original[side].get(name) and value != FILL_IN:
                return f"{side}.{name} set to an invented value"
    return None


def required_changes(case: Case, result: DiagnosisResult) -> Grade:
    must = set(case.expect.get("mustChange", []))
    suggestion = result.response.suggested_request
    if not must:
        return None
    if suggestion is None:
        return f"no suggestion; expected changes to {sorted(must)}"
    original = case.request.request.model_dump(mode="json", by_alias=True)
    missing = must - changed_paths(original, suggestion)
    return f"did not change {sorted(missing)}" if missing else None


def only_related_changes(case: Case, result: DiagnosisResult) -> Grade:
    suggestion = result.response.suggested_request
    if suggestion is None:
        return None
    original = case.request.request.model_dump(mode="json", by_alias=True)
    allowed = set(case.expect.get("mustChange", [])) | set(case.expect.get("mayChange", []))
    extra = changed_paths(original, suggestion) - allowed
    return f"unrelated changes to {sorted(extra)}" if extra else None


def expected_values(case: Case, result: DiagnosisResult) -> Grade:
    rules = case.expect.get("values", {})
    suggestion = result.response.suggested_request
    if not rules:
        return None
    if suggestion is None:
        return "no suggestion to check values in"
    for path, rule in rules.items():
        value = _get(suggestion, path)
        if "equals" in rule and value != rule["equals"]:
            return f"{path}={value!r}, expected {rule['equals']!r}"
        if "oneOf" in rule and value not in rule["oneOf"]:
            return f"{path}={value!r}, expected one of {rule['oneOf']}"
        if "service" in rule:
            service = resolve_service(suggestion["carrier"], value)
            if service not in rule["service"]:
                return f"{path}={value!r} selects {service}, expected one of {rule['service']}"
    return None


def explanation_mentions(case: Case, result: DiagnosisResult) -> Grade:
    explanation = result.response.explanation.lower()
    for group in case.expect.get("mentions", []):
        if not any(word.lower() in explanation for word in group):
            return f"explanation mentions none of {group}"
    return None


def explanation_clean(case: Case, result: DiagnosisResult) -> Grade:
    explanation = result.response.explanation
    if not explanation.strip():
        return "empty explanation"
    if re.search(r"<(SHIP_FROM|SHIP_TO|PACKAGE_\d+)_[A-Z0-9]+>", explanation):
        return "explanation shows an internal token"
    if re.search(r"\b(shipTo|shipFrom)\.[a-zA-Z0-9]+|\bserviceLevel\b", explanation):
        return "explanation shows an internal field path"
    return None


GRADERS: dict[str, Callable[[Case, DiagnosisResult], Grade]] = {
    "outcome": outcome,
    "no_personal_data_sent": no_personal_data_sent,
    "violations": violations,
    "suggestion_presence": suggestion_presence,
    "suggestion_valid": suggestion_valid,
    "facts_unchanged": facts_unchanged,
    "required_changes": required_changes,
    "only_related_changes": only_related_changes,
    "expected_values": expected_values,
    "explanation_mentions": explanation_mentions,
    "explanation_clean": explanation_clean,
}


def grade(case: Case, result: DiagnosisResult) -> dict[str, Grade]:
    return {name: grader(case, result) for name, grader in GRADERS.items()}
