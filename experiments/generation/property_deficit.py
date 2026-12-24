#!/usr/bin/env python3
"""Bayesian property scheduler for SkillGauge."""

from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path
from typing import Any, Dict, List, Sequence


EXPERIMENTS_DIR = Path(__file__).resolve().parents[1]
if str(EXPERIMENTS_DIR) not in sys.path:
    sys.path.insert(0, str(EXPERIMENTS_DIR))

from common import dump_json, load_json  # noqa: E402


def _property_lookup(property_set: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    return {
        str(item.get("property_id", "")).strip(): item
        for item in property_set.get("properties", [])
        if isinstance(item, dict) and str(item.get("property_id", "")).strip()
    }


def initialize_scheduler_state(
    property_set: Dict[str, Any],
    alpha0: float = 1.0,
    beta0: float = 1.0,
) -> Dict[str, Any]:
    property_ids = sorted(_property_lookup(property_set))
    return {
        "protocol": "beta_bernoulli_thompson_scheduler_v1",
        "alpha0": float(alpha0),
        "beta0": float(beta0),
        "iteration": 0,
        "history": [],
        "properties": {
            property_id: {
                "alpha": float(alpha0),
                "beta": float(beta0),
                "successes": 0,
                "failures": 0,
                "last_selected_iteration": 0,
                "last_outcome": "",
            }
            for property_id in property_ids
        },
    }


def _recompute_state(
    scheduler_state: Dict[str, Any],
    property_set: Dict[str, Any],
) -> Dict[str, Dict[str, Any]]:
    props = _property_lookup(property_set)
    alpha0 = float(scheduler_state.get("alpha0", 1.0))
    beta0 = float(scheduler_state.get("beta0", 1.0))
    history = list(scheduler_state.get("history", []))
    updated: Dict[str, Dict[str, Any]] = {}
    for property_id in props:
        successes = 0
        failures = 0
        last_selected_iteration = 0
        last_outcome = ""
        for step, entry in enumerate(history, start=1):
            if str(entry.get("property_id", "")).strip() != property_id:
                continue
            outcome = str(entry.get("outcome", "")).strip()
            if outcome == "success":
                successes += 1
            elif outcome == "failure":
                failures += 1
            last_selected_iteration = step
            last_outcome = outcome
        alpha = alpha0 + successes
        beta = beta0 + failures
        mean = alpha / (alpha + beta)
        variance = (alpha * beta) / (((alpha + beta) ** 2) * (alpha + beta + 1.0))
        updated[property_id] = {
            "alpha": round(alpha, 6),
            "beta": round(beta, 6),
            "successes": successes,
            "failures": failures,
            "posterior_mean": round(mean, 6),
            "posterior_variance": round(variance, 6),
            "last_selected_iteration": last_selected_iteration,
            "last_outcome": last_outcome,
        }
    scheduler_state["properties"] = updated
    scheduler_state["iteration"] = len(history)
    return updated


def score_properties(
    scheduler_state: Dict[str, Any],
    property_set: Dict[str, Any],
    rng_seed: int | None = None,
) -> List[Dict[str, Any]]:
    props = _property_lookup(property_set)
    state = _recompute_state(scheduler_state, property_set)
    rng = random.Random(rng_seed if rng_seed is not None else scheduler_state.get("iteration", 0) + 7)
    ranked: List[Dict[str, Any]] = []
    for property_id, property_record in props.items():
        item = state.get(property_id, {})
        alpha = float(item.get("alpha", 1.0))
        beta = float(item.get("beta", 1.0))
        sample = rng.betavariate(alpha, beta)
        ranked.append(
            {
                "property_id": property_id,
                "name": str(property_record.get("name", "")).strip(),
                "type": str(property_record.get("type", "")).strip(),
                "severity": str(property_record.get("severity", "")).strip(),
                "checker_kind": str(property_record.get("checker", {}).get("kind", "")).strip(),
                "alpha": round(alpha, 6),
                "beta": round(beta, 6),
                "successes": int(item.get("successes", 0)),
                "failures": int(item.get("failures", 0)),
                "posterior_mean": float(item.get("posterior_mean", 0.5)),
                "posterior_variance": float(item.get("posterior_variance", 0.0)),
                "thompson_sample": round(sample, 6),
                "last_selected_iteration": int(item.get("last_selected_iteration", 0)),
                "last_outcome": str(item.get("last_outcome", "")).strip(),
            }
        )
    ranked.sort(key=lambda item: (-float(item["thompson_sample"]), -float(item["posterior_mean"]), item["property_id"]))
    return ranked


def select_property(
    scheduler_state: Dict[str, Any],
    property_set: Dict[str, Any],
    rng_seed: int,
) -> Dict[str, Any]:
    ranked = score_properties(scheduler_state, property_set, rng_seed=rng_seed)
    if not ranked:
        raise RuntimeError("No properties available for scheduler selection.")
    return dict(ranked[0])


def update_scheduler_with_outcome(
    scheduler_state: Dict[str, Any],
    property_set: Dict[str, Any],
    property_id: str,
    discovered_new_witness: bool,
) -> Dict[str, Any]:
    entry = {
        "iteration": len(scheduler_state.get("history", [])) + 1,
        "property_id": property_id,
        "outcome": "success" if discovered_new_witness else "failure",
        "discovered_new_witness": bool(discovered_new_witness),
    }
    scheduler_state.setdefault("history", []).append(entry)
    _recompute_state(scheduler_state, property_set)
    return entry


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--properties", required=True)
    parser.add_argument("--scheduler-json", default="")
    parser.add_argument("--output-path", required=True)
    parser.add_argument("--select", action="store_true")
    parser.add_argument("--rng-seed", type=int, default=7)
    parser.add_argument("--update-property-id", default="")
    parser.add_argument("--new-witness", action="store_true")
    parser.add_argument("--alpha0", type=float, default=1.0)
    parser.add_argument("--beta0", type=float, default=1.0)
    return parser.parse_args(argv)


def main(argv: Sequence[str]) -> int:
    args = parse_args(argv)
    property_set = load_json(Path(args.properties))
    scheduler_state = (
        load_json(Path(args.scheduler_json))
        if args.scheduler_json
        else initialize_scheduler_state(property_set, alpha0=args.alpha0, beta0=args.beta0)
    )
    payload: Dict[str, Any] = {
        "scheduler_state": scheduler_state,
        "scores": score_properties(scheduler_state, property_set, rng_seed=args.rng_seed),
    }
    if args.select:
        payload["selected"] = select_property(scheduler_state, property_set, rng_seed=args.rng_seed)
    if args.update_property_id:
        payload["update"] = update_scheduler_with_outcome(
            scheduler_state,
            property_set,
            property_id=args.update_property_id,
            discovered_new_witness=args.new_witness,
        )
        payload["scores"] = score_properties(scheduler_state, property_set, rng_seed=args.rng_seed)
    dump_json(Path(args.output_path), payload)
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
