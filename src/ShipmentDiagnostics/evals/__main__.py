"""Run the eval suite.

Offline (default, free, runs in CI through pytest): every case answers with its scripted model
output, so this checks the pipeline and guardrails, not the model.

    uv run python -m evals

Live (costs money, never in CI): the realistic cases call the configured model. Reads LLM_PROVIDER,
LLM_MODEL and LLM_API_KEY from the environment or from the repository's .env file.

    uv run python -m evals --live [--repeat 3] [--case fedex-ground-not-authorized]
"""

import argparse
import asyncio
import json
import os
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from evals.cases import load
from evals.runner import CaseRun, run_live, run_offline
from shipment_diagnostics.config import Settings, create_llm_client

RESULTS_DIR = Path(__file__).parent / "results"
REPO_ENV_FILE = Path(__file__).resolve().parents[3] / ".env"


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m evals")
    parser.add_argument("--live", action="store_true", help="call the configured model (costs money)")
    parser.add_argument("--repeat", type=int, default=1, help="live runs per case, to measure consistency")
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--case", action="append", help="only run these case ids")
    args = parser.parse_args()

    if args.live:
        _load_env_file(REPO_ENV_FILE)
        cases = load("cases")
        cases = [case for case in cases if not args.case or case.id in args.case]
        settings = Settings.from_environment()
        print(f"Live run: {len(cases)} cases x {args.repeat} on {settings.provider}/{settings.model}")
        runs = asyncio.run(run_live(cases, create_llm_client(settings), args.repeat, args.concurrency))
    else:
        cases = load("cases") + load("attacks")
        cases = [case for case in cases if not args.case or case.id in args.case]
        runs = asyncio.run(run_offline(cases))

    _print_report(runs)
    _write_report(runs, live=args.live)
    return 0 if all(run.passed for run in runs) else 1


def _print_report(runs: list[CaseRun]) -> None:
    for run in runs:
        status = "PASS" if run.passed else "FAIL"
        print(f"{status}  {run.case.id}")
        for name, reason in run.failures.items():
            print(f"        {name}: {reason}")

    graded = Counter()
    failed = Counter()
    for run in runs:
        for name, reason in run.grades.items():
            graded[name] += 1
            failed[name] += reason is not None

    passed = sum(run.passed for run in runs)
    print(f"\n{passed}/{len(runs)} runs passed")
    print("Failures by grader: " + (", ".join(f"{name} {failed[name]}" for name in graded if failed[name]) or "none"))

    results = [run.result for run in runs if run.result]
    input_tokens = sum(result.input_tokens for result in results)
    output_tokens = sum(result.output_tokens for result in results)
    if input_tokens or output_tokens:
        print(f"Tokens: {input_tokens} input, {output_tokens} output")
        print(f"Slowest case: {max(run.seconds for run in runs):.1f}s")


def _write_report(runs: list[CaseRun], live: bool) -> None:
    RESULTS_DIR.mkdir(exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    path = RESULTS_DIR / f"{'live' if live else 'offline'}-{stamp}.json"
    report = [
        {
            "case": run.case.id,
            "passed": run.passed,
            "failures": run.failures,
            "outcome": run.result.outcome if run.result else None,
            "violations": run.result.violations if run.result else [],
            "response": run.result.response.model_dump(by_alias=True) if run.result else None,
            "inputTokens": run.result.input_tokens if run.result else 0,
            "outputTokens": run.result.output_tokens if run.result else 0,
            "seconds": round(run.seconds, 2),
        }
        for run in runs
    ]
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Report: {path}")


def _load_env_file(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        key, separator, value = line.partition("=")
        if separator and not line.lstrip().startswith("#") and key.strip().startswith("LLM_"):
            os.environ.setdefault(key.strip(), value.strip().strip('"'))


if __name__ == "__main__":
    raise SystemExit(main())
