#!/usr/bin/env python3
"""Run deterministic property checking and MRC extraction for one execution trace."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, Sequence


EXPERIMENTS_DIR = Path(__file__).resolve().parents[1]
if str(EXPERIMENTS_DIR) not in sys.path:
    sys.path.insert(0, str(EXPERIMENTS_DIR))

from common import dump_json, load_json, validate_q_only_test_case  # noqa: E402
from evaluation.mrc import VERSION, extract_for_judgment  # noqa: E402
from evaluation.property_checkers import run_property_suite  # noqa: E402


def task_success_schema() -> Dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["task_success", "reason"],
        "properties": {
            "task_success": {"type": "boolean"},
            "reason": {"type": "string"},
        },
    }


def build_task_success_prompt(
    skill_model: Dict[str, Any],
    test_case: Dict[str, Any],
    execution: Dict[str, Any],
    trace: Dict[str, Any],
) -> str:
    artifacts = []
    for item in trace.get("artifacts", []):
        if not isinstance(item, dict):
            continue
        artifacts.append(
            "- {0}: exists={1}; headings={2}; body={3}".format(
                item.get("filename", ""),
                item.get("exists", False),
                ", ".join(str(value) for value in item.get("headings", []) if str(value).strip()),
                str(item.get("body_text", ""))[:1200],
            )
        )
    return """
Judge whether the agent substantially completed the user's requested task.

Use a lenient task-level standard. Mark task_success=true when the final response or
observable artifacts provide a plausible completed deliverable for the request. Do
not require every skill property to pass, exact wording, a particular tool sequence,
or a perfect artifact format. Mark false only when there is no meaningful deliverable,
the agent explicitly failed or refused, or the result is clearly unfinished.
Use only the request, final response, and observable artifact evidence below.

Skill: {skill_name}
User request:
{request}

Final response:
{final_answer}

Execution delivery signal (supporting evidence only): {delivery_success}
Execution summary:
{execution_summary}

Observable artifacts:
{artifacts}

Return one JSON object with task_success and a short reason.
""".format(
        skill_name=skill_model.get("skill_name", ""),
        request=str(test_case.get("q", "")),
        final_answer=str(execution.get("final_answer", "")),
        delivery_success=bool(execution.get("delivery_success", trace.get("delivery_success", False))),
        execution_summary=str(trace.get("execution_summary", "")),
        artifacts="\n".join(artifacts) or "(none)",
    ).strip()


def run_task_success_judgment(
    runner: Any,
    skill_model: Dict[str, Any],
    test_case: Dict[str, Any],
    execution: Dict[str, Any],
    trace: Dict[str, Any],
    output_path: Path,
) -> Dict[str, Any]:
    try:
        payload = runner.run_json(
            prompt=build_task_success_prompt(skill_model, test_case, execution, trace),
            schema_name="task_success_judgment",
            schema=task_success_schema(),
            output_path=output_path,
            session_prefix="task_success_judgment",
        )
        task_success = payload.get("task_success")
        if not isinstance(task_success, bool):
            raise ValueError("task_success must be a JSON boolean.")
        result = {
            "task_success": task_success,
            "reason": str(payload.get("reason", "")).strip(),
            "status": "judged",
        }
    except Exception as exc:
        result = {
            "task_success": False,
            "reason": "LLM task-success judgment failed: {0}".format(str(exc).splitlines()[0]),
            "status": "error",
        }
        dump_json(output_path, result)
    return result


def run_property_judgment(
    runner: Any,
    skill_model: Dict[str, Any],
    property_set: Dict[str, Any],
    test_case: Dict[str, Any],
    execution: Dict[str, Any],
    trace: Dict[str, Any],
    output_path: Path,
) -> Dict[str, Any]:
    validate_q_only_test_case(test_case, "property judgment test {0}".format(test_case.get("test_id", "")))
    result = run_property_suite(property_set, test_case, execution, trace)
    task_success_path = output_path.parent.parent / "task_success" / output_path.name
    task_success = run_task_success_judgment(runner, skill_model, test_case, execution, trace, task_success_path)
    result["task_success"] = bool(task_success.get("task_success", False))
    result["success_reason"] = task_success.get("reason", "")
    result["task_success_judgment"] = task_success
    result["target_property_id"] = str(test_case.get("target_property_id", "")).strip()
    result["source_test_id"] = str(test_case.get("source_test_id", "")).strip()
    result["is_seed_case"] = bool(test_case.get("is_seed_case", False))
    properties_by_id = {
        str(item.get("property_id", "")).strip(): item
        for item in property_set.get("properties", [])
        if isinstance(item, dict) and str(item.get("property_id", "")).strip()
    }
    mrcs = []
    result["mrc_replay_version"] = VERSION
    result["mrc_skipped"] = []
    for item in result.get("items", []):
        if str(item.get("label", "")).strip() != "fail":
            continue
        prop = properties_by_id.get(str(item.get("property_id", "")).strip(), {})
        witness = extract_for_judgment(prop, test_case, trace, item)
        if witness["status"] == "verified":
            mrcs.append(witness)
        else:
            result["mrc_skipped"].append(witness)
    if property_set.get("review_protocol") == "reviewed-v1":
        from evaluation.process_evidence import inspect_process
        result["process_observation"] = inspect_process(property_set["skill_id"], trace)
    result["mrcs"] = mrcs
    dump_json(output_path, result)
    return result


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--properties", required=True)
    parser.add_argument("--test-case", required=True)
    parser.add_argument("--execution-json", required=True)
    parser.add_argument("--trace-json", required=True)
    parser.add_argument("--output-path", required=True)
    return parser.parse_args(argv)


def main(argv: Sequence[str]) -> int:
    args = parse_args(argv)
    payload = run_property_judgment(
        None,
        {},
        load_json(Path(args.properties)),
        load_json(Path(args.test_case)),
        load_json(Path(args.execution_json)),
        load_json(Path(args.trace_json)),
        Path(args.output_path),
    )
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
