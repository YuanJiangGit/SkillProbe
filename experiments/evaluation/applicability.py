#!/usr/bin/env python3
"""Applicability predicate Gamma(x,t) for contract-based skill testing."""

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


def applicability_schema(contract_ids: Sequence[str]) -> Dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["items"],
        "properties": {
            "items": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["contract_id", "applicable", "reason"],
                    "properties": {
                        "contract_id": {"type": "string", "enum": list(contract_ids)},
                        "applicable": {"type": "boolean"},
                        "reason": {"type": "string"},
                    },
                },
            }
        },
    }


def build_applicability_prompt(skill_model: Dict[str, Any], test_case: Dict[str, Any]) -> str:
    contract_lines = []
    for item in skill_model["contracts"]:
        contract_lines.append(
            "- {0} [{1}] scope={2} condition={3}".format(item["id"], item["type"], item["scope"], item["condition"])
        )
    return """
Evaluate the applicability predicate Gamma(x,t) for each contract item x under the test input t.

Definition:
- applicable=true only if the contract should be evaluated on this test input.
- Determine applicability from the test input only: q.
- Do not use hidden workflow assumptions or execution outcomes.
- If the contract does not apply to this test input, set applicable=false.
- Be careful with trigger clauses: a trigger can be applicable even when the skill should not activate, as long as the test is probing the trigger condition.

Skill:
{skill_name}
{description}

Contracts:
{contracts}

Test input:
{test_input}

Return one applicability result for every contract id.
""".format(
        skill_name=skill_model["skill_name"],
        description=skill_model["description"],
        contracts="\n".join(contract_lines),
        test_input=json.dumps(test_case, indent=2, ensure_ascii=True),
    ).strip()


def run_applicability(
    runner: GPTJsonRunner,
    skill_model: Dict[str, Any],
    test_case: Dict[str, Any],
    output_path: Path,
) -> Dict[str, Any]:
    try:
        payload = runner.run_json(
            prompt=build_applicability_prompt(skill_model, test_case),
            schema_name="applicability",
            schema=applicability_schema([item["id"] for item in skill_model["contracts"]]),
            output_path=output_path,
            session_prefix="applicability",
        )
    except Exception as exc:
        fallback_items = []
        for contract in skill_model["contracts"]:
            applicable = contract["type"] != "forbidden" or "global" in str(contract.get("scope", "")).lower()
            fallback_items.append(
                {
                    "contract_id": contract["id"],
                    "applicable": applicable,
                    "reason": "fallback after applicability error: {0}".format(str(exc).splitlines()[0]),
                }
            )
        payload = {"items": fallback_items}
    raw_items = payload.get("items")
    if not isinstance(raw_items, list):
        raw_items = []
    indexed = {item["contract_id"]: item for item in raw_items if isinstance(item, dict) and item.get("contract_id")}
    results = []
    for contract in skill_model["contracts"]:
        item = indexed.get(
            contract["id"],
            {"contract_id": contract["id"], "applicable": False, "reason": "missing model output"},
        )
        results.append(
            {
                "contract_id": contract["id"],
                "type": contract["type"],
                "applicable": bool(item.get("applicable", False)),
                "reason": item.get("reason", ""),
            }
        )
    output = {"test_id": test_case.get("test_id", ""), "items": results}
    dump_json(output_path, output)
    return output


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contracts", required=True)
    parser.add_argument("--test-case", required=True)
    parser.add_argument("--output-path", required=True)
    parser.add_argument("--timeout-seconds", type=int, default=180)
    return parser.parse_args(argv)


def main(argv: Sequence[str]) -> int:
    args = parse_args(argv)
    runner = GPTJsonRunner(timeout_seconds=args.timeout_seconds)
    run_applicability(runner, load_json(Path(args.contracts)), load_json(Path(args.test_case)), Path(args.output_path))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
