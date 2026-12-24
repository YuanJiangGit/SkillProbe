#!/usr/bin/env python3
"""Violation-oriented evaluation metrics for SkillGauge.

This module keeps the historical filename ``coverage.py`` for compatibility,
but the implementation now follows the violation-oriented metrics defined in
``main_skillTest.tex``:

- Violation Exposure Rate (VER)
- Unique Violation Ratio (UVR)
- Violation Diversity (VDiv)
- Area Under the Violation Discovery Curve (AUVDC)

The generation-side summary is also preserved so the violation-guided test
generator can prioritize contracts whose violations remain unseen, uncertain,
high-risk, or underrepresented.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Sequence


EXPERIMENTS_DIR = Path(__file__).resolve().parents[1]
if str(EXPERIMENTS_DIR) not in sys.path:
    sys.path.insert(0, str(EXPERIMENTS_DIR))

from common import dump_json, load_json  # noqa: E402


TYPE_TO_BUCKET = {
    "trigger": "T",
    "context": "C",
    "required": "R",
    "forbidden": "F",
}
TYPE_BUCKETS = ("T", "C", "R", "F")


def contract_groups(skill_model: Dict[str, Any]) -> Dict[str, List[str]]:
    groups = {bucket: [] for bucket in TYPE_BUCKETS}
    for item in skill_model.get("contracts", []):
        bucket = TYPE_TO_BUCKET.get(str(item.get("type", "")).strip(), "")
        contract_id = str(item.get("id", "")).strip()
        if bucket and contract_id:
            groups[bucket].append(contract_id)
    return groups


def _blank_state() -> Dict[str, Any]:
    return {
        "app_count": 0,
        "sat_count": 0,
        "vio_count": 0,
        "unc_count": 0,
        "judged_count": 0,
        "first_applicable_index": 0,
        "last_applicable_index": 0,
        "first_violation_index": 0,
        "last_violation_index": 0,
        "first_uncertain_index": 0,
        "last_uncertain_index": 0,
        "first_satisfaction_index": 0,
        "last_satisfaction_index": 0,
    }


def aggregate_contract_state(judgments: Sequence[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    state: Dict[str, Dict[str, Any]] = {}
    for index, judgment in enumerate(judgments, start=1):
        for item in judgment.get("items", []):
            contract_id = str(item.get("contract_id", "")).strip()
            if not contract_id:
                continue
            entry = state.setdefault(contract_id, _blank_state())
            entry["judged_count"] += 1
            applicable = bool(item.get("applicable", True))
            label = str(item.get("label", "")).strip()
            if applicable:
                entry["app_count"] += 1
                if not entry["first_applicable_index"]:
                    entry["first_applicable_index"] = index
                entry["last_applicable_index"] = index
            if label == "sat":
                entry["sat_count"] += 1
                if not entry["first_satisfaction_index"]:
                    entry["first_satisfaction_index"] = index
                entry["last_satisfaction_index"] = index
            elif label == "vio":
                entry["vio_count"] += 1
                if not entry["first_violation_index"]:
                    entry["first_violation_index"] = index
                entry["last_violation_index"] = index
            elif label == "unc":
                entry["unc_count"] += 1
                if not entry["first_uncertain_index"]:
                    entry["first_uncertain_index"] = index
                entry["last_uncertain_index"] = index
    return state


def _safe_div(numerator: float, denominator: float) -> float:
    return (numerator / denominator) if denominator else 0.0


def _median(values: Sequence[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2 == 1:
        return ordered[mid]
    return (ordered[mid - 1] + ordered[mid]) / 2.0


def generation_state_summary(skill_model: Dict[str, Any], judgments: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    state = aggregate_contract_state(judgments)
    executed_tests = len(judgments)
    total = max(1, executed_tests)
    items: List[Dict[str, Any]] = []
    for contract in skill_model.get("contracts", []):
        contract_id = str(contract.get("id", "")).strip()
        item_state = dict(_blank_state())
        item_state.update(state.get(contract_id, {}))
        app_count = int(item_state.get("app_count", 0))
        sat_count = int(item_state.get("sat_count", 0))
        vio_count = int(item_state.get("vio_count", 0))
        unc_count = int(item_state.get("unc_count", 0))
        support = _safe_div(app_count, total)
        satisfaction_rate = _safe_div(sat_count, app_count)
        violation_rate = _safe_div(vio_count, app_count)
        uncertainty_rate = _safe_div(unc_count, app_count)
        last_violation = int(item_state.get("last_violation_index", 0))
        staleness = max(0, executed_tests - last_violation) if executed_tests else 0
        items.append(
            {
                "contract_id": contract_id,
                "type": str(contract.get("type", "")).strip(),
                "condition": str(contract.get("condition", "")).strip(),
                "scope": str(contract.get("scope", "")).strip(),
                "state": item_state,
                "support": round(support, 6),
                "satisfaction_rate": round(satisfaction_rate, 6),
                "violation_rate": round(violation_rate, 6),
                "uncertainty_rate": round(uncertainty_rate, 6),
                "unique_violation_observed": bool(vio_count > 0),
                "staleness": staleness,
            }
        )
    return {
        "executed_tests": executed_tests,
        "contract_count": len(skill_model.get("contracts", [])),
        "items": items,
    }


def _test_violation_rows(judgments: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    rows = []
    for judgment in judgments:
        items = list(judgment.get("items", []))
        applicable_count = sum(1 for item in items if bool(item.get("applicable", True)))
        violated_contracts = sorted(judgment.get("violated_contracts", []))
        violated_count = len(violated_contracts)
        rows.append(
            {
                "test_id": str(judgment.get("test_id", "")).strip(),
                "applicable_count": applicable_count,
                "violated_count": violated_count,
                "VES": _safe_div(violated_count, applicable_count),
                "failure_revealing": bool(judgment.get("failure_revealing", False)),
                "violated_contracts": violated_contracts,
            }
        )
    return rows


def _discovery_curve(
    judgments: Sequence[Dict[str, Any]],
    all_contract_count: int,
) -> List[Dict[str, Any]]:
    seen: set[str] = set()
    rows: List[Dict[str, Any]] = []
    for index, judgment in enumerate(judgments, start=1):
        current = set(judgment.get("violated_contracts", []))
        new_ids = sorted(current - seen)
        seen.update(current)
        normalized = _safe_div(len(seen), all_contract_count)
        rows.append(
            {
                "execution_index": index,
                "test_id": str(judgment.get("test_id", "")).strip(),
                "new_violation_contracts": new_ids,
                "cumulative_unique_violations": len(seen),
                "normalized_unique_violations": round(normalized, 6),
            }
        )
    return rows


def compute_coverage(skill_model: Dict[str, Any], judgments: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    all_contract_ids = [str(contract.get("id", "")).strip() for contract in skill_model.get("contracts", []) if str(contract.get("id", "")).strip()]
    all_contract_count = len(all_contract_ids)
    groups = contract_groups(skill_model)
    contract_type_lookup = {
        str(contract.get("id", "")).strip(): TYPE_TO_BUCKET.get(str(contract.get("type", "")).strip(), "")
        for contract in skill_model.get("contracts", [])
    }
    state = aggregate_contract_state(judgments)
    per_test = _test_violation_rows(judgments)
    unique_violated = sorted({contract_id for judgment in judgments for contract_id in judgment.get("violated_contracts", [])})
    failure_revealing_count = sum(1 for row in per_test if row["failure_revealing"])
    ves_values = [float(row["VES"]) for row in per_test]
    task_success_values = [
        1.0 if judgment.get("task_success", False) else 0.0
        for judgment in judgments
    ]

    unique_by_type = {bucket: [] for bucket in TYPE_BUCKETS}
    for contract_id in unique_violated:
        bucket = contract_type_lookup.get(contract_id, "")
        if bucket:
            unique_by_type[bucket].append(contract_id)
    proportions = []
    for bucket in TYPE_BUCKETS:
        proportion = _safe_div(len(unique_by_type[bucket]), len(unique_violated))
        proportions.append(proportion)
    vdiv = 0.0
    for proportion in proportions:
        if proportion > 0.0:
            vdiv -= proportion * math.log(proportion)

    discovery_curve = _discovery_curve(judgments, all_contract_count)
    auvdc = _safe_div(
        sum(float(row["normalized_unique_violations"]) for row in discovery_curve),
        len(discovery_curve),
    )

    summary = {
        "contract_state": state,
        "generation_state": generation_state_summary(skill_model, judgments),
        "task_baseline": {
            "task_success_rate": round(_safe_div(sum(task_success_values), len(task_success_values)), 6),
        },
        "violation_metrics": {
            "VER": round(_safe_div(failure_revealing_count, len(judgments)), 6),
            "UVR": round(_safe_div(len(unique_violated), all_contract_count), 6),
            "VDiv": round(vdiv, 6),
            "AUVDC": round(auvdc, 6),
            "mean_VES": round(_safe_div(sum(ves_values), len(ves_values)), 6),
            "median_VES": round(_median(ves_values), 6),
            "failure_revealing_test_count": failure_revealing_count,
            "unique_violation_count": len(unique_violated),
            "unique_violated_contracts": unique_violated,
        },
        "violation_by_type": {
            "unique_violated_T": len(unique_by_type["T"]),
            "unique_violated_C": len(unique_by_type["C"]),
            "unique_violated_R": len(unique_by_type["R"]),
            "unique_violated_F": len(unique_by_type["F"]),
            "UVR_T": round(_safe_div(len(unique_by_type["T"]), len(groups["T"])), 6),
            "UVR_C": round(_safe_div(len(unique_by_type["C"]), len(groups["C"])), 6),
            "UVR_R": round(_safe_div(len(unique_by_type["R"]), len(groups["R"])), 6),
            "UVR_F": round(_safe_div(len(unique_by_type["F"]), len(groups["F"])), 6),
        },
        "discovery_curve": discovery_curve,
        "per_test_violation_rows": per_test,
    }
    return summary


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contracts", required=True)
    parser.add_argument("--judgments", nargs="+", required=True)
    parser.add_argument("--output-path", required=True)
    return parser.parse_args(argv)


def main(argv: Sequence[str]) -> int:
    args = parse_args(argv)
    skill_model = load_json(Path(args.contracts))
    judgments = [load_json(Path(path)) for path in args.judgments]
    summary = compute_coverage(skill_model, judgments)
    dump_json(Path(args.output_path), summary)
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
