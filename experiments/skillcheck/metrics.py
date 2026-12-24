"""Metric and CSV helpers for SkillCheck."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set

from common import dump_json
from evaluation.property_metrics import compute_property_metrics


RQ_METRICS = ["task_success", "violated_property_count", "per_test_property_violation_rate", "CER", "UPV", "MRC"]


def mean(values: Sequence[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def write_csv(path: Path, rows: Sequence[Dict[str, Any]], skip_fields: Optional[Set[str]] = None) -> None:
    if not rows:
        dump_json(path.with_suffix(".empty.json"), {"rows": 0})
        return
    skip_fields = skip_fields or set()
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = sorted({key for row in rows for key in row.keys() if key not in skip_fields})
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fieldnames})


def discovery_stats(judgments: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    seen_properties: Set[str] = set()
    seen_mrcs: Set[str] = set()
    time_to_first_counterexample = 0
    curve = []
    for index, judgment in enumerate(judgments, start=1):
        current_props = {str(item).strip() for item in judgment.get("violated_properties", []) if str(item).strip()}
        current_mrcs = {
            str(item.get("signature", "")).strip()
            for item in judgment.get("mrcs", [])
            if isinstance(item, dict) and str(item.get("signature", "")).strip()
        }
        new_props = sorted(current_props - seen_properties)
        new_mrcs = sorted(current_mrcs - seen_mrcs)
        if time_to_first_counterexample == 0 and (new_props or new_mrcs):
            time_to_first_counterexample = index
        seen_properties.update(current_props)
        seen_mrcs.update(current_mrcs)
        curve.append(
            {
                "execution_index": index,
                "test_id": judgment.get("test_id", ""),
                "new_properties": new_props,
                "new_mrcs": new_mrcs,
                "cumulative_unique_properties": len(seen_properties),
                "cumulative_unique_mrcs": len(seen_mrcs),
            }
        )
    return {
        "time_to_first_counterexample": time_to_first_counterexample,
        "unique_violated_property_count": len(seen_properties),
        "unique_mrc_count": len(seen_mrcs),
        "discovery_curve": curve,
    }


def test_record(
    subject_id: str,
    run_id: str,
    method: str,
    property_set: Dict[str, Any],
    test_case: Dict[str, Any],
    judgment: Dict[str, Any],
    order_index: int,
    active_property_ids: Sequence[str],
) -> Dict[str, Any]:
    singleton = compute_property_metrics(property_set, [judgment], target_property_ids=active_property_ids)
    task_success = bool(judgment.get("task_success", False))
    record: Dict[str, Any] = {
        "subject_id": subject_id,
        "run_id": run_id,
        "method": method,
        "test_id": test_case["test_id"],
        "execution_index": order_index,
        "failure_revealing": bool(judgment.get("failure_revealing", False)),
        "task_success": 1.0 if task_success else 0.0,
        "violated_property_count": len(judgment.get("violated_properties", [])),
        "violated_properties": judgment.get("violated_properties", []),
        "target_property_id": test_case.get("target_property_id", ""),
    }
    record["per_test_property_violation_rate"] = singleton["per_test_rows"][0]["per_test_property_violation_rate"] if singleton.get("per_test_rows") else 0.0
    record["CER"] = singleton["property_metrics"]["CER"]
    record["UPV"] = singleton["property_metrics"]["UPV"]
    record["MRC"] = float(singleton["property_metrics"]["MRC"])
    return record


def summarize_tests(records: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    failure = [record for record in records if record.get("failure_revealing")]
    nonfailure = [record for record in records if not record.get("failure_revealing")]
    comparisons: Dict[str, Any] = {}
    for metric in RQ_METRICS:
        failure_values = [float(record.get(metric, 0.0)) for record in failure]
        nonfailure_values = [float(record.get(metric, 0.0)) for record in nonfailure]
        comparisons[metric] = {
            "failure_mean": round(mean(failure_values), 6),
            "nonfailure_mean": round(mean(nonfailure_values), 6),
            "mean_delta_failure_minus_nonfailure": round(mean(failure_values) - mean(nonfailure_values), 6),
        }
    return {"analysis_unit": "test", "failure_group_count": len(failure), "nonfailure_group_count": len(nonfailure), "comparisons": comparisons}


def summarize_methods(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    buckets: Dict[str, Dict[str, List[float]]] = {}
    for row in rows:
        method = str(row.get("method", "")).strip()
        buckets.setdefault(method, {"CER": [], "UPV": [], "MRC": [], "task_success_rate": []})
        buckets[method]["CER"].append(float(row.get("CER", 0.0)))
        buckets[method]["UPV"].append(float(row.get("UPV", 0.0)))
        buckets[method]["MRC"].append(float(row.get("MRC", 0.0)))
        buckets[method]["task_success_rate"].append(float(row.get("task_success_rate", 0.0)))
    return {
        method: {
            "CER_mean": round(mean(values["CER"]), 6),
            "UPV_mean": round(mean(values["UPV"]), 6),
            "MRC_mean": round(mean(values["MRC"]), 6),
            "task_success_rate_mean": round(mean(values["task_success_rate"]), 6),
            "run_count": len(values["CER"]),
        }
        for method, values in buckets.items()
    }
