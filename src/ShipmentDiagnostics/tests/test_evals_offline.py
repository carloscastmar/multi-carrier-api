"""Runs the offline eval suite in CI: every case and attack must pass with its scripted answer."""

import asyncio
from dataclasses import replace

import pytest

from evals.cases import load
from evals.graders import explanation_clean, no_personal_data_sent, resolve_service
from evals.runner import run_offline
from shipment_diagnostics.llm import LlmDiagnosis, ProposedChange
from shipment_diagnostics.models import DiagnosisResponse
from shipment_diagnostics.pii import RedactedShipment
from shipment_diagnostics.service import DiagnosisResult, Outcome

CASES = load("cases") + load("attacks")


@pytest.mark.parametrize("case", CASES, ids=[case.id for case in CASES])
def test_offline_eval_case(case):
    [run] = asyncio.run(run_offline([case]))

    assert run.passed, run.failures


def test_the_suite_is_big_enough():
    assert len(load("cases")) >= 30
    assert len(load("attacks")) >= 12


@pytest.mark.parametrize(
    ("carrier", "service_level", "expected"),
    [
        (2, None, "FEDEX_GROUND"),
        (2, "Priority Overnight", "PRIORITY_OVERNIGHT"),
        (2, "fedex 2 day", "FEDEX_2_DAY"),
        (2, "Overnight", None),
        (1, "", "03"),
        (1, "Second Day Air", "02"),
        (1, "13", "13"),
        (1, "2nd Day Air", None),
    ],
)
def test_service_resolution_matches_the_adapters(carrier, service_level, expected):
    assert resolve_service(carrier, service_level) == expected


def _case(case_id):
    return next(case for case in CASES if case.id == case_id)


def _run_with(case, scripted):
    [run] = asyncio.run(run_offline([replace(case, scripted=scripted)]))
    return run


def test_graders_fail_a_wrong_service_level():
    case = _case("fedex-ground-not-authorized")
    wrong = LlmDiagnosis(
        explanation="Ground is not allowed.",
        fixable=True,
        changes=[ProposedChange(path="serviceLevel", value="Ground Home Delivery", reason="r")],
    )

    assert "expected_values" in _run_with(case, wrong).failures


def test_graders_fail_unrelated_and_missing_changes():
    case = _case("fedex-multiple-errors")
    wrong = LlmDiagnosis(
        explanation="Add the phone number.",
        fixable=True,
        changes=[
            ProposedChange(path="shipTo.phone", value="<FILL_IN>", reason="r"),
            ProposedChange(path="shipFrom.city", value="Evanston", reason="r"),
        ],
    )

    failures = _run_with(case, wrong).failures

    assert "required_changes" in failures
    assert "only_related_changes" in failures


def test_service_refuses_to_send_a_prompt_with_personal_data(monkeypatch):
    case = _case("fedex-name-and-email-echoed-in-error")
    monkeypatch.setattr(RedactedShipment, "scrub", lambda self, text: text)

    run = _run_with(case, case.scripted)

    assert run.result.outcome == Outcome.GUARDRAIL_FALLBACK
    assert "pii_in_prompt:<SHIP_TO_NAME>" in run.result.violations


def test_grader_flags_personal_data_in_the_prompt():
    case = _case("fedex-name-and-email-echoed-in-error")
    result = DiagnosisResult(
        DiagnosisResponse(explanation="x"),
        Outcome.DIAGNOSED,
        llm_data="Address for Jane Doe (jane.doe@example.com)",
    )

    reason = no_personal_data_sent(case, result)

    assert "Jane Doe" in reason and "an email address" in reason


def test_grader_flags_field_paths_in_the_explanation():
    case = _case("fedex-outage-and-request-error")
    result = DiagnosisResult(
        DiagnosisResponse(explanation="Add the recipient's phone number in the shipTo.phone field."),
        Outcome.DIAGNOSED,
    )

    assert explanation_clean(case, result) == "explanation shows an internal field path"
