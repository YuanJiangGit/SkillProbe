"""Execution and judgment helpers for SkillCheck."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any, Dict

from common import GPTJsonRunner, OpenClawRunner, dump_json, load_json, validate_q_only_test_case
from evaluation.mrc import VERSION
from evaluation.property_runner import run_property_judgment
from execution.openclaw_runner import run_execution
from execution.trace_loader import build_observable_trace


def execute_and_judge(
    execution_runner: OpenClawRunner,
    llm_runner: GPTJsonRunner,
    skill_model: Dict[str, Any],
    property_set: Dict[str, Any],
    skill_material: str,
    native_skill_loaded: bool,
    test_case: Dict[str, Any],
    target_repo: Path,
    method_out: Path,
    force: bool,
    host_receipts: Path | None = None,
) -> Dict[str, Any]:
    validate_q_only_test_case(test_case, "test {0}".format(test_case.get("test_id", "")))
    test_id = str(test_case["test_id"])
    judgment_path = method_out / "judgments" / f"{test_id}.json"
    execution_path = method_out / "executions" / f"{test_id}.json"
    if judgment_path.exists() and execution_path.exists() and not force:
        judgment = load_json(judgment_path)
        if judgment.get("mrc_replay_version") != VERSION:
            raise ValueError("Incompatible cached MRC judgment. Use a fresh output directory.")
        execution = load_json(execution_path)
        judgment["execution_success"] = bool(judgment.get("task_success", False))
        judgment.setdefault("target_property_id", str(test_case.get("target_property_id", "")).strip())
        return judgment

    dump_json(method_out / "tests" / f"{test_id}.json", test_case)
    execution = run_execution(
        execution_runner,
        skill_model,
        test_case,
        target_repo,
        execution_path,
        skill_material=skill_material,
        native_skill_loaded=native_skill_loaded,
    )
    trace = build_observable_trace(execution)
    protocol = property_set.get("review_protocol")
    if protocol in ("observed-v2", "observed-v3"):
        from execution.observed import attach
        trace = attach(trace, execution, property_set["skill_id"], receipts=host_receipts, v3=protocol == "observed-v3")
    elif protocol == "behavioral-v1":
        from execution.behavior_observer import collect
        trace["observable_events"].extend(collect(execution, property_set["skill_id"]))
    if protocol == "observed-v3":
        from skillcheck.provenance import record_session
        record_session(execution, trace, method_out, test_id)
    dump_json(method_out / "traces" / f"{test_id}.json", trace)
    judgment = run_property_judgment(llm_runner, skill_model, property_set, test_case, execution, trace, judgment_path)
    judgment["execution_success"] = bool(judgment.get("task_success", False))
    judgment["target_property_id"] = str(test_case.get("target_property_id", "")).strip()
    judgment["source_test_id"] = str(test_case.get("source_test_id", "")).strip()
    judgment["is_seed_case"] = bool(test_case.get("is_seed_case", False))
    dump_json(judgment_path, judgment)
    return judgment


def is_timeout_exception(exc: BaseException) -> bool:
    if isinstance(exc, subprocess.TimeoutExpired):
        return True
    text = str(exc).lower()
    return "timed out" in text or "timeout" in text


def is_recoverable_llm_exception(exc: BaseException) -> bool:
    text = str(exc).lower()
    return (
        "http 524" in text
        or "http 429" in text
        or "http 500" in text
        or "http 502" in text
        or "http 503" in text
        or "empty response body" in text
        or "non-json response" in text
        or "internal error" in text
        or "try again" in text
    )


def drop_record(test_case: Dict[str, Any], exc: BaseException, phase: str, execution_index: int) -> Dict[str, Any]:
    reason = str(exc).strip() or exc.__class__.__name__
    return {
        "test_id": test_case.get("test_id", ""),
        "method": test_case.get("method", ""),
        "source_seed_id": test_case.get("source_seed_id", ""),
        "source_test_id": test_case.get("source_test_id", ""),
        "generation_attempt": test_case.get("generation_attempt", 0),
        "target_property_id": test_case.get("target_property_id", ""),
        "target_properties": test_case.get("target_properties", []),
        "drop_phase": phase,
        "drop_kind": "timeout" if is_timeout_exception(exc) else "execution_error",
        "drop_reason": reason.splitlines()[0][:1000],
        "execution_attempt_index": execution_index,
    }

