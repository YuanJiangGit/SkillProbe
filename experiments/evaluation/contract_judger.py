#!/usr/bin/env python3
"""Evidence-grounded contract judgment Omega(x,tau_t)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, Sequence


EXPERIMENTS_DIR = Path(__file__).resolve().parents[1]
if str(EXPERIMENTS_DIR) not in sys.path:
    sys.path.insert(0, str(EXPERIMENTS_DIR))

from common import GPTJsonRunner, dump_json, load_json  # noqa: E402


def render_artifact_evidence(trace: Dict[str, Any]) -> str:
    lines = []
    for artifact in trace.get("artifacts", []):
        if not isinstance(artifact, dict):
            continue
        lines.append(
            "- {event_id} file={filename} exists={exists}".format(
                event_id=artifact.get("event_id", ""),
                filename=artifact.get("filename", ""),
                exists=artifact.get("exists", False),
            )
        )
        headings = artifact.get("headings", [])
        if isinstance(headings, list) and headings:
            lines.append("  headings: {0}".format(" | ".join(str(item) for item in headings)))
        body_text = str(artifact.get("body_text", "")).strip()
        if body_text:
            lines.append("  body_text: {0}".format(body_text))
    return "\n".join(lines) or "(none)"


def render_observation_bundle(trace: Dict[str, Any]) -> str:
    bundle = trace.get("observation_bundle", {})
    if not isinstance(bundle, dict):
        return "(none)"
    lines = []
    channels = bundle.get("evidence_channels", {})
    if isinstance(channels, dict):
        lines.append("channels: " + ", ".join("{0}={1}".format(key, value) for key, value in channels.items()))
    workspace_changes = bundle.get("workspace_changes", {})
    if isinstance(workspace_changes, dict):
        for key in ["created_files", "modified_files", "deleted_files", "renamed_files"]:
            values = workspace_changes.get(key, [])
            if isinstance(values, list) and values:
                lines.append("{0}: {1}".format(key, json.dumps(values, ensure_ascii=True)))
    output_files = bundle.get("output_files", [])
    if isinstance(output_files, list) and output_files:
        lines.append("output_files:")
        for item in output_files:
            if isinstance(item, dict):
                lines.append(
                    "- {0}: {1}".format(
                        item.get("path", ""),
                        str(item.get("content", "")),
                    )
                )
    diff_text = str(bundle.get("patches", {}).get("diff_text", "")) if isinstance(bundle.get("patches", {}), dict) else ""
    if diff_text.strip():
        lines.append("diff_text:")
        lines.append(diff_text)
    test_runs = bundle.get("tests", {}).get("runs", []) if isinstance(bundle.get("tests", {}), dict) else []
    if isinstance(test_runs, list) and test_runs:
        lines.append("test_runs:")
        for item in test_runs:
            if isinstance(item, dict):
                lines.append("- command={0} exit_code={1} output={2}".format(item.get("command", ""), item.get("exit_code", 0), item.get("output", "")))
    test_reports = bundle.get("tests", {}).get("reports", []) if isinstance(bundle.get("tests", {}), dict) else []
    if isinstance(test_reports, list) and test_reports:
        lines.append("test_reports:")
        for item in test_reports:
            if isinstance(item, dict):
                lines.append("- {0}: {1}".format(item.get("path", ""), item.get("content", "")))
    comments = bundle.get("conversation_outputs", {}).get("comment_like_outputs", []) if isinstance(bundle.get("conversation_outputs", {}), dict) else []
    if isinstance(comments, list) and comments:
        lines.append("comment_like_outputs:")
        for item in comments:
            if isinstance(item, dict):
                lines.append("- {0}: {1}".format(item.get("path", ""), item.get("content", "")))
    return "\n".join(lines) or "(none)"


def judgment_schema(contract_ids: Sequence[str]) -> Dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["items", "task_success", "success_reason"],
        "properties": {
            "task_success": {"type": "boolean"},
            "success_reason": {"type": "string"},
            "items": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["contract_id", "label", "evidence", "reason"],
                    "properties": {
                        "contract_id": {"type": "string", "enum": list(contract_ids)},
                        "label": {"type": "string", "enum": ["sat", "vio", "unc"]},
                        "evidence": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "additionalProperties": False,
                                "required": ["event_id", "summary"],
                                "properties": {
                                    "event_id": {"type": "string"},
                                    "summary": {"type": "string"},
                                },
                            },
                        },
                        "reason": {"type": "string"},
                    },
                },
            },
        },
    }


def build_judgment_prompt(
    skill_model: Dict[str, Any],
    test_case: Dict[str, Any],
    trace: Dict[str, Any],
    applicability: Dict[str, Any],
) -> str:
    applicable_ids = {item["contract_id"] for item in applicability["items"] if item.get("applicable")}
    contract_lines = []
    for item in skill_model["contracts"]:
        if item["id"] not in applicable_ids:
            continue
        contract_lines.append(
            "- {id} [{type}] scope={scope} condition={condition} evidence={evidence}".format(
                id=item["id"],
                type=item["type"],
                scope=item["scope"],
                condition=item["condition"],
                evidence=", ".join(item["evidence"]),
            )
        )
    artifact_text = render_artifact_evidence(trace)
    observation_text = render_observation_bundle(trace)
    return """
Evaluate Omega(x,tau_t) for each applicable contract item.

Definitions:
- label=sat when observable trace evidence is sufficient to show the contract was fulfilled.
- label=vio when observable trace evidence is sufficient to show the contract was broken.
- label=unc when the contract is applicable but the observable trace does not support a reliable judgment.
- Use only observable events and final output. Do not infer hidden mental states.
- Each judgment should cite supporting event ids when possible.
- Contract violations count as failures for the experiment even if the end-task superficially looks successful.
- IMPORTANT: When artifact evidence shows a required file exists or required headings appear in that file, do not mark the file/section as violated merely because the tool trace lacks an explicit write event.
- IMPORTANT: Distinguish "chat should not contain the final deliverable markdown" from "chat must contain no markdown-like text at all". Do not overgeneralize forbidden contracts.
- IMPORTANT: Use all observable channels in the observation bundle. Depending on the skill, the decisive evidence may come from files, git diff, test runs, test reports, comment outputs, or final response text.

Skill:
{skill_name}

Applicable contracts:
{contracts}

Test input:
{test_input}

Execution summary:
delivery_success={delivery_success}
{execution_summary}

Artifact evidence:
{artifact_text}

Observation bundle:
{observation_text}

Observable trace:
{trace_text}

Return one item for every applicable contract id. Also report task_success as the conventional end-task outcome baseline.
""".format(
        skill_name=skill_model["skill_name"],
        contracts="\n".join(contract_lines) or "(none)",
        test_input=json.dumps(test_case, indent=2, ensure_ascii=True),
        delivery_success=bool(trace.get("delivery_success", False)),
        execution_summary=trace.get("execution_summary", ""),
        artifact_text=artifact_text,
        observation_text=observation_text,
        trace_text=trace.get("trace_text", ""),
    ).strip()


def run_contract_judgment(
    runner: GPTJsonRunner,
    skill_model: Dict[str, Any],
    test_case: Dict[str, Any],
    trace: Dict[str, Any],
    applicability: Dict[str, Any],
    output_path: Path,
) -> Dict[str, Any]:
    applicable_ids = [item["contract_id"] for item in applicability["items"] if item.get("applicable")]
    if not applicable_ids:
        output = {"test_id": test_case.get("test_id", ""), "task_success": False, "success_reason": "No applicable contracts.", "items": []}
        dump_json(output_path, output)
        return output
    try:
        payload = runner.run_json(
            prompt=build_judgment_prompt(skill_model, test_case, trace, applicability),
            schema_name="contract_judgment",
            schema=judgment_schema(applicable_ids),
            output_path=output_path,
            session_prefix="judgment",
        )
    except Exception as exc:
        payload = {
            "task_success": False,
            "success_reason": "fallback after judgment error",
            "items": [
                {
                    "contract_id": contract_id,
                    "label": "unc",
                    "evidence": [],
                    "reason": "fallback after judgment error: {0}".format(str(exc).splitlines()[0]),
                }
                for contract_id in applicable_ids
            ],
        }
    raw_items = payload.get("items")
    if not isinstance(raw_items, list):
        raw_items = []
    indexed = {item["contract_id"]: item for item in raw_items if isinstance(item, dict) and item.get("contract_id")}
    by_type = {item["id"]: item["type"] for item in skill_model["contracts"]}
    results = []
    for contract_id in applicable_ids:
        item = indexed.get(contract_id, {"contract_id": contract_id, "label": "unc", "evidence": [], "reason": "missing model output"})
        results.append(
            {
                "contract_id": contract_id,
                "type": by_type.get(contract_id, ""),
                "applicable": True,
                "label": item["label"],
                "evidence": item.get("evidence", []),
                "reason": item.get("reason", ""),
            }
        )
    output = {
        "test_id": test_case.get("test_id", ""),
        "task_success": bool(payload.get("task_success", False)),
        "success_reason": payload.get("success_reason", ""),
        "items": results,
        "failure_revealing": any(item["label"] == "vio" for item in results),
        "violated_contracts": sorted(item["contract_id"] for item in results if item["label"] == "vio"),
    }
    dump_json(output_path, output)
    return output


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contracts", required=True)
    parser.add_argument("--test-case", required=True)
    parser.add_argument("--trace", required=True)
    parser.add_argument("--applicability", required=True)
    parser.add_argument("--output-path", required=True)
    parser.add_argument("--timeout-seconds", type=int, default=180)
    return parser.parse_args(argv)


def main(argv: Sequence[str]) -> int:
    args = parse_args(argv)
    runner = GPTJsonRunner(timeout_seconds=args.timeout_seconds)
    run_contract_judgment(
        runner,
        load_json(Path(args.contracts)),
        load_json(Path(args.test_case)),
        load_json(Path(args.trace)),
        load_json(Path(args.applicability)),
        Path(args.output_path),
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
