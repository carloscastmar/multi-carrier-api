import asyncio
import time
from dataclasses import dataclass

from evals.cases import Case
from evals.graders import Grade, grade
from shipment_diagnostics.llm import LlmClient, ScriptedLlmClient
from shipment_diagnostics.service import DiagnosisResult, DiagnosisService


@dataclass
class CaseRun:
    case: Case
    result: DiagnosisResult | None
    grades: dict[str, Grade]
    seconds: float
    error: str | None = None

    @property
    def passed(self) -> bool:
        return self.error is None and all(reason is None for reason in self.grades.values())

    @property
    def failures(self) -> dict[str, str]:
        if self.error:
            return {"error": self.error}
        return {name: reason for name, reason in self.grades.items() if reason is not None}


def offline_client(case: Case) -> LlmClient:
    return ScriptedLlmClient(lambda _instructions, _data: case.scripted)


async def run_case(case: Case, llm: LlmClient) -> CaseRun:
    started = time.perf_counter()
    try:
        result = await DiagnosisService(llm).diagnose(case.request)
    except Exception as error:  # an eval run reports failures instead of stopping
        return CaseRun(case, None, {}, time.perf_counter() - started, error=f"{type(error).__name__}: {error}")
    return CaseRun(case, result, grade(case, result), time.perf_counter() - started)


async def run_offline(cases: list[Case]) -> list[CaseRun]:
    return [await run_case(case, offline_client(case)) for case in cases]


async def run_live(cases: list[Case], llm: LlmClient, repeat: int, concurrency: int) -> list[CaseRun]:
    semaphore = asyncio.Semaphore(concurrency)

    async def guarded(case: Case) -> CaseRun:
        async with semaphore:
            return await run_case(case, llm)

    return await asyncio.gather(*(guarded(case) for case in cases for _ in range(repeat)))
