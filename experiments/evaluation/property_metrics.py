#!/usr/bin/env python3
"""Property-centric evaluation metrics for SkillGauge."""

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


def _safe_div(numerator: float, denominator: float) -> float:
    return (numerator / denominator) if denominator else 0.0


def _normalize_target_property_ids(target_property_ids: Sequence[str] | None) -> List[str]:
    if not target_property_ids:
        return []
    return [str(item).strip() for item in target_property_ids if str(item).strip()]


def _filter_property_set(property_set: Dict[str, Any], target_property_ids: Sequence[str] | None) -> Dict[str, Any]:
    selected = _normalize_target_property_ids(target_property_ids)
    if not selected:
        return dict(property_set)
    keep = set(selected)
    filtered = dict(property_set)
    filtered["properties"] = [
        dict(item)
        for item in property_set.get("properties", [])
        if isinstance(item, dict) and str(item.get("property_id", "")).strip() in keep
    ]
    return filtered


def _filter_judgment(judgment: Dict[str, Any], target_property_ids: Sequence[str] | None) -> Dict[str, Any]:
    selected = _normalize_target_property_ids(target_property_ids)
    if not selected:
        return dict(judgment)
    keep = set(selected)
    filtered = dict(judgment)
    filtered_items = [
        dict(item)
        for item in judgment.get("items", [])
        if isinstance(item, dict) and str(item.get("property_id", "")).strip() in keep
    ]
    filtered_violated = [
        str(item).strip()
        for item in judgment.get("violated_properties", [])
        if str(item).strip() in keep
    ]
    filtered_mrcs = [
        dict(item)
        for item in judgment.get("mrcs", [])
        if isinstance(item, dict) and str(item.get("property_id", "")).strip() in keep
    ]
    filtered["items"] = filtered_items
    filtered["violated_properties"] = sorted(set(filtered_violated))
    filtered["mrcs"] = filtered_mrcs
    filtered["failure_revealing"] = bool(filtered["violated_properties"])
    return filtered


def compute_property_metrics(
    property_set: Dict[str, Any],
    judgments: Sequence[Dict[str, Any]],
    target_property_ids: Sequence[str] | None = None,
) -> Dict[str, Any]:
    # Each judgment corresponds to a uniquely identified
    # request instance. Identical request texts may occur
    # across independently executed property-directed seeds.
    # CER is computed over judged request instances.
    seen_test_ids: set[str] = set()
    for judgment in judgments:
        test_id = judgment.get("test_id")
        if not isinstance(test_id, str) or not test_id.strip():
            raise ValueError("Each judgment must have a nonempty string test_id.")
        if test_id in seen_test_ids:
            raise ValueError("Duplicate judged request instance test_id: {0}".format(test_id))
        seen_test_ids.add(test_id)
    filtered_property_set = _filter_property_set(property_set, target_property_ids)
    filtered_judgments = [_filter_judgment(judgment, target_property_ids) for judgment in judgments]
    property_ids = [str(item.get("property_id", "")).strip() for item in filtered_property_set.get("properties", []) if str(item.get("property_id", "")).strip()]
    failure_revealing_count = sum(1 for item in filtered_judgments if bool(item.get("failure_revealing", False)))
    violated_properties = sorted({prop for judgment in filtered_judgments for prop in judgment.get("violated_properties", [])})

    mrc_signatures = []
    for judgment in filtered_judgments:
        for item in judgment.get("mrcs", []):
            signature = str(item.get("signature", "")).strip()
            if signature:
                mrc_signatures.append(signature)
    unique_mrcs = sorted(set(mrc_signatures))

    per_test_rows: List[Dict[str, Any]] = []
    discovery_curve: List[Dict[str, Any]] = []
    seen_props: set[str] = set()
    seen_mrcs: set[str] = set()
    for index, judgment in enumerate(filtered_judgments, start=1):
        applicable = [item for item in judgment.get("items", []) if bool(item.get("applicable", False))]
        failed = [item for item in judgment.get("items", []) if str(item.get("label", "")).strip() == "fail"]
        applicable_count = len(applicable)
        failed_count = len(failed)
        per_test_rows.append(
            {
                "test_id": str(judgment.get("test_id", "")).strip(),
                "task_success": 1.0 if judgment.get("task_success") else 0.0,
                "failure_revealing": bool(judgment.get("failure_revealing", False)),
                "applicable_property_count": applicable_count,
                "violated_property_count": failed_count,
                "per_test_property_violation_rate": _safe_div(failed_count, applicable_count),
                "violated_properties": sorted(judgment.get("violated_properties", [])),
            }
        )
        current_props = set(judgment.get("violated_properties", []))
        current_mrcs = {str(item.get("signature", "")).strip() for item in judgment.get("mrcs", []) if str(item.get("signature", "")).strip()}
        new_props = sorted(current_props - seen_props)
        new_mrcs = sorted(current_mrcs - seen_mrcs)
        seen_props.update(current_props)
        seen_mrcs.update(current_mrcs)
        discovery_curve.append(
            {
                "execution_index": index,
                "test_id": str(judgment.get("test_id", "")).strip(),
                "new_properties": new_props,
                "new_mrcs": new_mrcs,
                "cumulative_unique_properties": len(seen_props),
                "cumulative_unique_mrcs": len(seen_mrcs),
            }
        )

    coverage = {}
    from collections import Counter
    for p in filtered_property_set["properties"]:
        pid = p["property_id"]
        items = [item for row in filtered_judgments for item in row["items"] if item["property_id"] == pid]
        labels = Counter(item["label"] for item in items)
        coverage[pid] = {
            "scope": p.get("scope", {}).get("request_predicate", ""),
            "labels": dict(labels),
            "evaluated": labels["pass"] + labels["fail"],
            "na_reasons": dict(Counter(item.get("audit", {}).get("rule", "unknown")
                                       for item in items if item["label"] == "na")),
        }
    return {
        **({"evidence_coverage": coverage} if coverage else {}),
        "task_baseline": {
            "task_success_rate": round(_safe_div(sum(1.0 if judgment.get("task_success") else 0.0 for judgment in filtered_judgments), len(filtered_judgments)), 6),
        },
        "property_metrics": {
            "CER": round(_safe_div(failure_revealing_count, len(filtered_judgments)), 6),
            "UPV": round(_safe_div(len(violated_properties), len(property_ids)), 6),
            "MRC": len(unique_mrcs),
            "failure_revealing_test_count": failure_revealing_count,
            "unique_violated_property_count": len(violated_properties),
            "unique_violated_properties": violated_properties,
            "unique_mrc_count": len(unique_mrcs),
            "unique_mrc_signatures": unique_mrcs,
            "target_property_ids": property_ids,
        },
        "per_test_rows": per_test_rows,
        "discovery_curve": discovery_curve,
    }


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--properties", required=True)
    parser.add_argument("--judgments", nargs="+", required=True)
    parser.add_argument("--output-path", required=True)
    return parser.parse_args(argv)


def main(argv: Sequence[str]) -> int:
    args = parse_args(argv)
    property_set = load_json(Path(args.properties))
    judgments = [load_json(Path(path)) for path in args.judgments]
    summary = compute_property_metrics(property_set, judgments)
    dump_json(Path(args.output_path), summary)
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
