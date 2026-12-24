#!/usr/bin/env python3
"""Discriminative coverage metrics for contract-based skill testing.

This script separates applicability-style coverage signals from violation-style
failure outcomes. It computes:

- AppCov(B): union applicability coverage over a batch.
- AppCov_T/C/R/F: type-wise batch applicability coverage.
- FrontierGain(t | D_prev): newly covered applicable contracts contributed by a
  test relative to previously covered contracts.
- RareCoverageGain(t | D_prev): rarity-weighted frontier gain, rewarding tests
  that newly cover contracts that only a few tests trigger.
- TypeBalancedCoverage(t): whether a test covers contract types in a balanced
  way rather than concentrating on a single type.

It also reports whether these metrics separate failure-revealing and
non-failure-revealing tests better than task success.
"""

from __future__ import annotations

import argparse
import json
import math
import random
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Sequence, Tuple


EXPERIMENTS_DIR = Path(__file__).resolve().parents[1]
if str(EXPERIMENTS_DIR) not in sys.path:
    sys.path.insert(0, str(EXPERIMENTS_DIR))

from common import dump_json, ensure_dir, load_json  # noqa: E402


TYPE_ORDER = ("T", "C", "R", "F")
TYPE_NAME_MAP = {
    "trigger": "T",
    "context": "C",
    "required": "R",
    "forbidden": "F",
}


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contracts", required=True)
    parser.add_argument("--applicability", nargs="+", required=True)
    parser.add_argument("--judgments", nargs="+", required=True)
    parser.add_argument("--executions", nargs="+", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--batch-size", type=int, default=10)
    parser.add_argument(
        "--random-orders",
        type=int,
        default=256,
        help="Monte Carlo permutations used to average order-sensitive frontier metrics.",
    )
    parser.add_argument("--random-seed", type=int, default=7)
    return parser.parse_args(argv)


def load_records(paths: Sequence[str], key: str = "test_id") -> Dict[str, Dict[str, Any]]:
    data: Dict[str, Dict[str, Any]] = {}
    for raw_path in paths:
        payload = load_json(Path(raw_path))
        test_id = str(payload.get(key, "")).strip()
        if not test_id:
            raise ValueError("Missing test_id in {0}".format(raw_path))
        data[test_id] = payload
    return data


def contract_metadata(skill_model: Dict[str, Any]) -> Tuple[Dict[str, str], Dict[str, List[str]]]:
    by_id: Dict[str, str] = {}
    groups: Dict[str, List[str]] = {name: [] for name in TYPE_ORDER}
    for item in skill_model.get("contracts", []):
        contract_id = str(item.get("id", "")).strip()
        bucket = TYPE_NAME_MAP.get(str(item.get("type", "")).strip(), "")
        if not contract_id or not bucket:
            continue
        by_id[contract_id] = bucket
        groups[bucket].append(contract_id)
    return by_id, groups


def applicable_ids(applicability: Dict[str, Any]) -> List[str]:
    output = []
    for item in applicability.get("items", []):
        if bool(item.get("applicable")):
            contract_id = str(item.get("contract_id", "")).strip()
            if contract_id:
                output.append(contract_id)
    return sorted(set(output))


def count_by_type(contract_ids: Iterable[str], contract_types: Dict[str, str]) -> Dict[str, int]:
    counts = {name: 0 for name in TYPE_ORDER}
    for contract_id in contract_ids:
        bucket = contract_types.get(contract_id, "")
        if bucket:
            counts[bucket] += 1
    return counts


def safe_div(numerator: float, denominator: float) -> float:
    return (numerator / denominator) if denominator else 0.0


def normalized_entropy(weights: Sequence[float]) -> float:
    positive = [value for value in weights if value > 0.0]
    if len(positive) <= 1:
        return 0.0
    total = sum(positive)
    if total <= 0.0:
        return 0.0
    entropy = 0.0
    for value in positive:
        probability = value / total
        entropy -= probability * math.log(probability)
    return entropy / math.log(len(weights))


def type_balanced_coverage(
    applicable_counts: Dict[str, int],
    group_sizes: Dict[str, int],
) -> float:
    rates = []
    covered_type_count = 0
    active_type_count = 0
    for bucket in TYPE_ORDER:
        total = group_sizes.get(bucket, 0)
        if total <= 0:
            rates.append(0.0)
            continue
        active_type_count += 1
        rate = safe_div(float(applicable_counts.get(bucket, 0)), float(total))
        rates.append(rate)
        if rate > 0.0:
            covered_type_count += 1
    if active_type_count <= 1:
        return 1.0 if covered_type_count == active_type_count and active_type_count > 0 else 0.0
    breadth = covered_type_count / active_type_count
    balance = normalized_entropy(rates)
    return breadth * balance


def union_coverage(contract_ids: Iterable[str], total_contract_ids: Sequence[str]) -> float:
    universe = list(total_contract_ids)
    if not universe:
        return 0.0
    covered = set(contract_ids)
    return len(covered.intersection(universe)) / len(universe)


def rarity_weights(test_applicability: Dict[str, List[str]], universe: Sequence[str]) -> Dict[str, float]:
    frequency = {contract_id: 0 for contract_id in universe}
    for ids in test_applicability.values():
        for contract_id in set(ids):
            if contract_id in frequency:
                frequency[contract_id] += 1
    weights = {}
    for contract_id in universe:
        freq = frequency.get(contract_id, 0)
        weights[contract_id] = (1.0 / freq) if freq > 0 else 0.0
    return weights


def score_pairwise_auc(positive: Sequence[float], negative: Sequence[float]) -> float:
    if not positive or not negative:
        return 0.5
    wins = 0.0
    total = 0.0
    for pos in positive:
        for neg in negative:
            total += 1.0
            if pos > neg:
                wins += 1.0
            elif pos == neg:
                wins += 0.5
    return wins / total if total else 0.5


def balanced_accuracy_at_threshold(
    scores: Sequence[float],
    labels: Sequence[int],
    threshold: float,
    positive_if_ge: bool,
) -> float:
    tp = tn = fp = fn = 0
    for score, label in zip(scores, labels):
        predicted = 1 if (score >= threshold if positive_if_ge else score <= threshold) else 0
        if predicted == 1 and label == 1:
            tp += 1
        elif predicted == 0 and label == 0:
            tn += 1
        elif predicted == 1 and label == 0:
            fp += 1
        else:
            fn += 1
    tpr = safe_div(tp, tp + fn)
    tnr = safe_div(tn, tn + fp)
    return 0.5 * (tpr + tnr)


def discrimination_summary(
    test_rows: Sequence[Dict[str, Any]],
    metric_names: Sequence[str],
) -> Dict[str, Any]:
    labels = [1 if bool(row.get("failure_revealing")) else 0 for row in test_rows]
    summary: Dict[str, Any] = {}
    for metric_name in metric_names:
        values = [float(row.get(metric_name, 0.0)) for row in test_rows]
        positive_values = [value for value, label in zip(values, labels) if label == 1]
        negative_values = [value for value, label in zip(values, labels) if label == 0]
        positive_mean = sum(positive_values) / len(positive_values) if positive_values else 0.0
        negative_mean = sum(negative_values) / len(negative_values) if negative_values else 0.0
        higher_is_more_failure = positive_mean >= negative_mean
        oriented_positive = positive_values if higher_is_more_failure else [-value for value in positive_values]
        oriented_negative = negative_values if higher_is_more_failure else [-value for value in negative_values]
        auc = score_pairwise_auc(oriented_positive, oriented_negative)
        cliffs_delta = 2.0 * auc - 1.0
        thresholds = sorted(set(values))
        best_balanced_accuracy = 0.5
        best_threshold = thresholds[0] if thresholds else 0.0
        for threshold in thresholds:
            score = balanced_accuracy_at_threshold(values, labels, threshold, positive_if_ge=higher_is_more_failure)
            if score > best_balanced_accuracy:
                best_balanced_accuracy = score
                best_threshold = threshold
        summary[metric_name] = {
            "failure_mean": positive_mean,
            "nonfailure_mean": negative_mean,
            "direction": "higher_is_more_failure" if higher_is_more_failure else "lower_is_more_failure",
            "mean_gap": positive_mean - negative_mean,
            "auc": auc,
            "cliffs_delta": cliffs_delta,
            "best_balanced_accuracy": best_balanced_accuracy,
            "best_threshold": best_threshold,
        }
    ranked = sorted(summary.items(), key=lambda item: (item[1]["auc"], item[1]["best_balanced_accuracy"]), reverse=True)
    return {
        "metric_count": len(metric_names),
        "metrics": summary,
        "ranking_by_auc": [name for name, _payload in ranked],
    }


def build_batches(test_ids: Sequence[str], batch_size: int) -> List[List[str]]:
    if batch_size <= 0:
        raise ValueError("batch_size must be positive")
    return [list(test_ids[index : index + batch_size]) for index in range(0, len(test_ids), batch_size)]


def batch_metrics(
    batches: Sequence[Sequence[str]],
    per_test: Dict[str, Dict[str, Any]],
    all_contract_ids: Sequence[str],
    group_sizes: Dict[str, int],
    contract_types: Dict[str, str],
) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for batch_index, batch_ids in enumerate(batches, start=1):
        union_ids = set()
        union_by_type = {name: set() for name in TYPE_ORDER}
        success_values: List[float] = []
        failure_values: List[float] = []
        frontier_values: List[float] = []
        rare_values: List[float] = []
        balance_values: List[float] = []
        for test_id in batch_ids:
            row = per_test[test_id]
            applicable = set(row["applicable_ids"])
            union_ids.update(applicable)
            for contract_id in applicable:
                bucket = contract_types.get(contract_id, "")
                if bucket:
                    union_by_type[bucket].add(contract_id)
            success_values.append(float(row["task_success"]))
            failure_values.append(float(row["failure_revealing"]))
            frontier_values.append(float(row["expected_frontier_gain_rate"]))
            rare_values.append(float(row["expected_rare_coverage_gain"]))
            balance_values.append(float(row["type_balanced_coverage"]))
        batch_row = {
            "batch_id": "batch_{0:03d}".format(batch_index),
            "test_ids": list(batch_ids),
            "batch_size": len(batch_ids),
            "task_success_rate": sum(success_values) / len(success_values) if success_values else 0.0,
            "failure_rate": sum(failure_values) / len(failure_values) if failure_values else 0.0,
            "AppCov": union_coverage(union_ids, all_contract_ids),
            "avg_expected_frontier_gain_rate": sum(frontier_values) / len(frontier_values) if frontier_values else 0.0,
            "avg_expected_rare_coverage_gain": sum(rare_values) / len(rare_values) if rare_values else 0.0,
            "avg_type_balanced_coverage": sum(balance_values) / len(balance_values) if balance_values else 0.0,
        }
        for bucket in TYPE_ORDER:
            batch_row["AppCov_{0}".format(bucket)] = safe_div(len(union_by_type[bucket]), group_sizes.get(bucket, 0))
        rows.append(batch_row)
    return rows


def frontier_metrics_for_order(
    ordered_test_ids: Sequence[str],
    test_applicability: Dict[str, List[str]],
    rarity: Dict[str, float],
    all_contract_ids: Sequence[str],
    group_sizes: Dict[str, int],
    contract_types: Dict[str, str],
) -> Dict[str, Dict[str, float]]:
    covered: set[str] = set()
    total_weight = sum(rarity.get(contract_id, 0.0) for contract_id in all_contract_ids) or 1.0
    output: Dict[str, Dict[str, float]] = {}
    for test_id in ordered_test_ids:
        current = set(test_applicability.get(test_id, []))
        new_ids = current - covered
        counts = count_by_type(current, contract_types)
        output[test_id] = {
            "frontier_gain_count": float(len(new_ids)),
            "frontier_gain_rate": safe_div(len(new_ids), len(all_contract_ids)),
            "rare_coverage_gain_raw": sum(rarity.get(contract_id, 0.0) for contract_id in new_ids),
            "rare_coverage_gain": safe_div(
                sum(rarity.get(contract_id, 0.0) for contract_id in new_ids),
                total_weight,
            ),
            "cumulative_appcov": union_coverage(covered.union(current), all_contract_ids),
            "type_balanced_coverage": type_balanced_coverage(counts, group_sizes),
        }
        covered.update(current)
    return output


def average_frontier_metrics(
    ordered_test_ids: Sequence[str],
    test_applicability: Dict[str, List[str]],
    rarity: Dict[str, float],
    all_contract_ids: Sequence[str],
    group_sizes: Dict[str, int],
    contract_types: Dict[str, str],
    random_orders: int,
    random_seed: int,
) -> Dict[str, Dict[str, float]]:
    observed = frontier_metrics_for_order(
        ordered_test_ids,
        test_applicability,
        rarity,
        all_contract_ids,
        group_sizes,
        contract_types,
    )
    if random_orders <= 0 or len(ordered_test_ids) <= 1:
        return {
            test_id: {
                "observed_frontier_gain_count": metrics["frontier_gain_count"],
                "observed_frontier_gain_rate": metrics["frontier_gain_rate"],
                "observed_rare_coverage_gain": metrics["rare_coverage_gain"],
                "observed_rare_coverage_gain_raw": metrics["rare_coverage_gain_raw"],
                "observed_cumulative_appcov": metrics["cumulative_appcov"],
                "type_balanced_coverage": metrics["type_balanced_coverage"],
                "expected_frontier_gain_count": metrics["frontier_gain_count"],
                "expected_frontier_gain_rate": metrics["frontier_gain_rate"],
                "expected_rare_coverage_gain": metrics["rare_coverage_gain"],
                "expected_rare_coverage_gain_raw": metrics["rare_coverage_gain_raw"],
            }
            for test_id, metrics in observed.items()
        }
    accumulator: Dict[str, Dict[str, float]] = {
        test_id: {
            "frontier_gain_count": 0.0,
            "frontier_gain_rate": 0.0,
            "rare_coverage_gain": 0.0,
            "rare_coverage_gain_raw": 0.0,
        }
        for test_id in ordered_test_ids
    }
    rng = random.Random(random_seed)
    permutation = list(ordered_test_ids)
    for _index in range(random_orders):
        rng.shuffle(permutation)
        sample = frontier_metrics_for_order(
            permutation,
            test_applicability,
            rarity,
            all_contract_ids,
            group_sizes,
            contract_types,
        )
        for test_id, metrics in sample.items():
            accumulator[test_id]["frontier_gain_count"] += metrics["frontier_gain_count"]
            accumulator[test_id]["frontier_gain_rate"] += metrics["frontier_gain_rate"]
            accumulator[test_id]["rare_coverage_gain"] += metrics["rare_coverage_gain"]
            accumulator[test_id]["rare_coverage_gain_raw"] += metrics["rare_coverage_gain_raw"]
    output: Dict[str, Dict[str, float]] = {}
    for test_id in ordered_test_ids:
        obs = observed[test_id]
        acc = accumulator[test_id]
        output[test_id] = {
            "observed_frontier_gain_count": obs["frontier_gain_count"],
            "observed_frontier_gain_rate": obs["frontier_gain_rate"],
            "observed_rare_coverage_gain": obs["rare_coverage_gain"],
            "observed_rare_coverage_gain_raw": obs["rare_coverage_gain_raw"],
            "observed_cumulative_appcov": obs["cumulative_appcov"],
            "type_balanced_coverage": obs["type_balanced_coverage"],
            "expected_frontier_gain_count": acc["frontier_gain_count"] / random_orders,
            "expected_frontier_gain_rate": acc["frontier_gain_rate"] / random_orders,
            "expected_rare_coverage_gain": acc["rare_coverage_gain"] / random_orders,
            "expected_rare_coverage_gain_raw": acc["rare_coverage_gain_raw"] / random_orders,
        }
    return output


def main(argv: Sequence[str]) -> int:
    args = parse_args(argv)
    output_dir = Path(args.output_dir)
    ensure_dir(output_dir)

    skill_model = load_json(Path(args.contracts))
    contract_types, groups = contract_metadata(skill_model)
    all_contract_ids = [item["id"] for item in skill_model.get("contracts", []) if item.get("id")]
    group_sizes = {bucket: len(groups[bucket]) for bucket in TYPE_ORDER}

    applicability = load_records(args.applicability)
    judgments = load_records(args.judgments)
    executions = load_records(args.executions)

    test_ids = sorted(set(applicability) & set(judgments) & set(executions))
    if not test_ids:
        raise ValueError("No overlapping test ids across applicability, judgments, and executions.")

    test_applicability = {test_id: applicable_ids(applicability[test_id]) for test_id in test_ids}
    rarity = rarity_weights(test_applicability, all_contract_ids)
    order_metrics = average_frontier_metrics(
        test_ids,
        test_applicability,
        rarity,
        all_contract_ids,
        group_sizes,
        contract_types,
        args.random_orders,
        args.random_seed,
    )

    per_test_rows: List[Dict[str, Any]] = []
    per_test_lookup: Dict[str, Dict[str, Any]] = {}
    for test_id in test_ids:
        applicable = test_applicability[test_id]
        applicable_set = set(applicable)
        counts = count_by_type(applicable_set, contract_types)
        execution = executions[test_id]
        judgment = judgments[test_id]
        row: Dict[str, Any] = {
            "test_id": test_id,
            "task_success": 1.0 if bool(judgment.get("task_success", False)) else 0.0,
            "failure_revealing": 1.0 if bool(judgment.get("failure_revealing", False)) else 0.0,
            "applicable_count": len(applicable_set),
            "applicable_ids": sorted(applicable_set),
            "AppCov": safe_div(len(applicable_set), len(all_contract_ids)),
            "TypeBalancedCoverage": order_metrics[test_id]["type_balanced_coverage"],
            "type_balanced_coverage": order_metrics[test_id]["type_balanced_coverage"],
        }
        for bucket in TYPE_ORDER:
            row["applicable_count_{0}".format(bucket)] = counts[bucket]
            row["AppCov_{0}".format(bucket)] = safe_div(counts[bucket], group_sizes[bucket])
        row.update(order_metrics[test_id])
        per_test_rows.append(row)
        per_test_lookup[test_id] = row

    batches = build_batches(test_ids, args.batch_size)
    batch_rows = batch_metrics(batches, per_test_lookup, all_contract_ids, group_sizes, contract_types)

    discrimination = discrimination_summary(
        per_test_rows,
        [
            "task_success",
            "AppCov",
            "AppCov_T",
            "AppCov_C",
            "AppCov_R",
            "AppCov_F",
            "expected_frontier_gain_rate",
            "expected_rare_coverage_gain",
            "type_balanced_coverage",
        ],
    )
    baseline_auc = discrimination["metrics"]["task_success"]["auc"]
    better_than_success = {}
    for metric_name, payload in discrimination["metrics"].items():
        if metric_name == "task_success":
            continue
        better_than_success[metric_name] = {
            "better_than_task_success_by_auc": payload["auc"] > baseline_auc,
            "auc_delta_vs_task_success": payload["auc"] - baseline_auc,
        }

    summary = {
        "n_tests": len(test_ids),
        "n_batches": len(batch_rows),
        "batch_size": args.batch_size,
        "random_orders": args.random_orders,
        "contracts_total": len(all_contract_ids),
        "contracts_by_type": group_sizes,
        "discrimination": discrimination,
        "better_than_task_success": better_than_success,
    }

    dump_json(output_dir / "per_test_metrics.json", per_test_rows)
    dump_json(output_dir / "batch_metrics.json", batch_rows)
    dump_json(output_dir / "summary.json", summary)
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
