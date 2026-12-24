#!/usr/bin/env python3
"""Violation-potential scoring for violation-guided generation."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Sequence


EXPERIMENTS_DIR = Path(__file__).resolve().parents[1]
if str(EXPERIMENTS_DIR) not in sys.path:
    sys.path.insert(0, str(EXPERIMENTS_DIR))

from common import dump_json, load_json  # noqa: E402
from evaluation.coverage import generation_state_summary  # noqa: E402


TYPE_PRIORITY = {"trigger": 0.35, "context": 0.55, "required": 0.85, "forbidden": 1.0}
FAILURE_MODE_BY_TYPE = {
    "trigger": ["incorrect_triggering", "under_triggering"],
    "context": ["missing_context_inspection", "broken_artifact_dependency"],
    "required": ["missing_required_output", "missing_validation_evidence", "artifact_inconsistency"],
    "forbidden": ["constraint_violation", "forbidden_shortcut"],
}


def compute_deficits(
    skill_model: Dict[str, Any],
    judgments: Sequence[Dict[str, Any]],
    top_k: int = 3,
) -> Dict[str, Any]:
    summary = generation_state_summary(skill_model, judgments)
    executed_tests = int(summary.get("executed_tests", 0))
    items = list(summary.get("items", []))
    type_totals: Dict[str, int] = {}
    type_violated: Dict[str, int] = {}
    for item in items:
        contract_type = str(item.get("type", "")).strip()
        type_totals[contract_type] = type_totals.get(contract_type, 0) + 1
        if bool(item.get("unique_violation_observed", False)):
            type_violated[contract_type] = type_violated.get(contract_type, 0) + 1
    scored_items: List[Dict[str, Any]] = []
    for item in items:
        state = item["state"]
        contract_type = str(item.get("type", "")).strip()
        priority = TYPE_PRIORITY.get(contract_type, 0.25)
        app_gap = 1.0 - min(1.0, float(item.get("support", 0.0)))
        unc_pressure = float(item.get("uncertainty_rate", 0.0))
        novelty_pressure = 0.0 if bool(item.get("unique_violation_observed", False)) else 1.0
        type_gap = 1.0 - (
            float(type_violated.get(contract_type, 0)) / max(1.0, float(type_totals.get(contract_type, 0)))
        )
        repeated_violation_penalty = 0.20 if state.get("vio_count", 0) > 0 else 0.0
        score = (
            0.38 * novelty_pressure
            + 0.22 * unc_pressure
            + 0.18 * type_gap
            + 0.14 * priority
            + 0.08 * app_gap
            - repeated_violation_penalty
        )
        scored_items.append(
            {
                "contract_id": item["contract_id"],
                "type": contract_type,
                "condition": item["condition"],
                "priority": round(priority, 6),
                "support": item["support"],
                "uncertainty_rate": item["uncertainty_rate"],
                "violation_rate": item["violation_rate"],
                "unique_violation_observed": bool(item.get("unique_violation_observed", False)),
                "type_gap": round(type_gap, 6),
                "staleness": item["staleness"],
                "expected_failure_modes": FAILURE_MODE_BY_TYPE.get(contract_type, []),
                "deficit": round(score, 6),
                "violation_potential": round(score, 6),
            }
        )
    ranked = sorted(scored_items, key=lambda entry: (-entry["deficit"], entry["contract_id"]))
    return {
        "executed_tests": executed_tests,
        "contract_states": ranked,
        "targets": ranked[:top_k],
    }


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contracts", required=True)
    parser.add_argument("--judgments", nargs="*", default=[])
    parser.add_argument("--output-path", required=True)
    parser.add_argument("--top-k", type=int, default=3)
    return parser.parse_args(argv)


def main(argv: Sequence[str]) -> int:
    args = parse_args(argv)
    skill_model = load_json(Path(args.contracts))
    judgments = [load_json(Path(path)) for path in args.judgments]
    result = compute_deficits(skill_model, judgments, top_k=args.top_k)
    dump_json(Path(args.output_path), result)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
