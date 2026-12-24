#!/usr/bin/env python3
"""Event attribution for refutation-guided counterexample search."""

from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Sequence


EXPERIMENTS_DIR = Path(__file__).resolve().parents[1]
if str(EXPERIMENTS_DIR) not in sys.path:
    sys.path.insert(0, str(EXPERIMENTS_DIR))

from common import dump_json, load_json  # noqa: E402
from generation.failure_likelihood import FailureLikelihoodPredictor  # noqa: E402


def _rebuild_trace(trace: Dict[str, Any], events: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    cloned = copy.deepcopy(trace)
    cloned["observable_events"] = list(events)
    cloned["trace_text"] = "\n".join(
        "[{0}] {1}: {2}".format(
            item.get("event_id", ""),
            item.get("type", ""),
            str(item.get("content", "")).strip(),
        )
        for item in cloned.get("observable_events", [])
        if isinstance(item, dict)
    )
    return cloned


def top_k_parent_traces_for_property(
    property_record: Dict[str, Any],
    predictor: FailureLikelihoodPredictor,
    traces_by_test_id: Dict[str, Dict[str, Any]],
    tests_by_id: Dict[str, Dict[str, Any]],
    judgments_by_test_id: Dict[str, Dict[str, Any]],
    top_k: int = 3,
) -> List[Dict[str, Any]]:
    ranked: List[Dict[str, Any]] = []
    property_id = str(property_record.get("property_id", "")).strip()
    for test_id, trace in traces_by_test_id.items():
        test_case = tests_by_id.get(test_id, {})
        if not test_case:
            continue
        judgment = judgments_by_test_id.get(test_id, {})
        item_lookup = {
            str(item.get("property_id", "")).strip(): item
            for item in judgment.get("items", [])
            if isinstance(item, dict) and str(item.get("property_id", "")).strip()
        }
        score = predictor.score(property_record, test_case, trace, judgment_item=item_lookup.get(property_id))
        ranked.append(
            {
                "test_id": test_id,
                "mu": float(score.get("mu", 0.0)),
                "source": str(score.get("source", "")),
            }
        )
    ranked.sort(key=lambda item: (-item["mu"], item["test_id"]))
    return ranked[:top_k]


def compute_leave_one_out_attribution(
    property_record: Dict[str, Any],
    predictor: FailureLikelihoodPredictor,
    test_case: Dict[str, Any],
    trace: Dict[str, Any],
    top_k: int = 5,
) -> Dict[str, Any]:
    events = [item for item in trace.get("observable_events", []) if isinstance(item, dict)]
    if not events:
        return {
            "property_id": str(property_record.get("property_id", "")).strip(),
            "test_id": str(test_case.get("test_id", "")).strip(),
            "base_mu": 0.0,
            "event_scores": [],
            "selected_event": {},
            "typed_summary": {"by_type": {}, "top_types": []},
        }
    base = predictor.score(property_record, test_case, trace, allow_oracle=False)
    base_mu = float(base.get("mu", 0.0))
    event_scores: List[Dict[str, Any]] = []
    by_type: Dict[str, float] = {}
    counts_by_type: Dict[str, int] = {}
    for index, event in enumerate(events):
        candidate_events = events[:index] + events[index + 1 :]
        candidate_trace = _rebuild_trace(trace, candidate_events)
        candidate = predictor.score(property_record, test_case, candidate_trace, allow_oracle=False)
        candidate_mu = float(candidate.get("mu", 0.0))
        delta = base_mu - candidate_mu
        event_type = str(event.get("type", "")).strip() or "unknown"
        by_type[event_type] = by_type.get(event_type, 0.0) + delta
        counts_by_type[event_type] = counts_by_type.get(event_type, 0) + 1
        event_scores.append(
            {
                "event_id": str(event.get("event_id", "")).strip(),
                "event_type": event_type,
                "delta": round(delta, 6),
                "mu_without_event": round(candidate_mu, 6),
                "summary": str(event.get("content", "")).strip()[:500],
            }
        )
    event_scores.sort(key=lambda item: (-item["delta"], item["event_id"]))
    top_events = event_scores[:top_k]
    selected_event = top_events[0] if top_events else {}
    typed_rows = []
    for event_type, total in by_type.items():
        typed_rows.append(
            {
                "event_type": event_type,
                "aggregate_delta": round(total, 6),
                "count": counts_by_type.get(event_type, 0),
                "mean_delta": round(total / max(1, counts_by_type.get(event_type, 0)), 6),
            }
        )
    typed_rows.sort(key=lambda item: (-item["aggregate_delta"], item["event_type"]))
    return {
        "property_id": str(property_record.get("property_id", "")).strip(),
        "test_id": str(test_case.get("test_id", "")).strip(),
        "base_mu": round(base_mu, 6),
        "event_scores": top_events,
        "selected_event": selected_event,
        "typed_summary": {
            "by_type": typed_rows,
            "top_types": [item["event_type"] for item in typed_rows[:3]],
        },
    }


def attribute_property_counterexample_context(
    property_record: Dict[str, Any],
    predictor: FailureLikelihoodPredictor,
    traces_by_test_id: Dict[str, Dict[str, Any]],
    tests_by_id: Dict[str, Dict[str, Any]],
    judgments_by_test_id: Dict[str, Dict[str, Any]],
    parent_top_k: int = 3,
    event_top_k: int = 5,
) -> Dict[str, Any]:
    parents = top_k_parent_traces_for_property(
        property_record=property_record,
        predictor=predictor,
        traces_by_test_id=traces_by_test_id,
        tests_by_id=tests_by_id,
        judgments_by_test_id=judgments_by_test_id,
        top_k=parent_top_k,
    )
    attributions = []
    for parent in parents:
        test_id = str(parent.get("test_id", "")).strip()
        trace = traces_by_test_id.get(test_id, {})
        test_case = tests_by_id.get(test_id, {})
        if not trace or not test_case:
            continue
        attributions.append(
            compute_leave_one_out_attribution(
                property_record=property_record,
                predictor=predictor,
                test_case=test_case,
                trace=trace,
                top_k=event_top_k,
            )
        )
    selected = None
    if attributions:
        selected = max(
            attributions,
            key=lambda item: (
                float(item.get("selected_event", {}).get("delta", 0.0)),
                float(item.get("base_mu", 0.0)),
            ),
        )
    return {
        "property_id": str(property_record.get("property_id", "")).strip(),
        "parents": parents,
        "attributions": attributions,
        "selected_parent": selected or {},
        "selected_event": (selected or {}).get("selected_event", {}),
        "typed_attribution_summary": (selected or {}).get("typed_summary", {"by_type": [], "top_types": []}),
    }


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--properties", required=True)
    parser.add_argument("--property-id", required=True)
    parser.add_argument("--tests-json", required=True)
    parser.add_argument("--traces-json", required=True)
    parser.add_argument("--judgments-json", required=True)
    parser.add_argument("--predictor-summary", required=True)
    parser.add_argument("--output-path", required=True)
    parser.add_argument("--parent-top-k", type=int, default=3)
    parser.add_argument("--event-top-k", type=int, default=5)
    return parser.parse_args(argv)


def main(argv: Sequence[str]) -> int:
    args = parse_args(argv)
    property_set = load_json(Path(args.properties))
    property_lookup = {
        str(item.get("property_id", "")).strip(): item
        for item in property_set.get("properties", [])
        if isinstance(item, dict) and str(item.get("property_id", "")).strip()
    }
    predictor_summary = load_json(Path(args.predictor_summary))
    predictor = FailureLikelihoodPredictor(
        property_set=property_set,
        property_stats=predictor_summary.get("dataset", {}).get("property_stats", {}),
        training_manifest=predictor_summary.get("training_manifest", {}),
    )
    payload = attribute_property_counterexample_context(
        property_record=property_lookup[args.property_id],
        predictor=predictor,
        traces_by_test_id=load_json(Path(args.traces_json)),
        tests_by_id=load_json(Path(args.tests_json)),
        judgments_by_test_id=load_json(Path(args.judgments_json)),
        parent_top_k=args.parent_top_k,
        event_top_k=args.event_top_k,
    )
    dump_json(Path(args.output_path), payload)
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
