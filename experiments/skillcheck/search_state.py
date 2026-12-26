"""Property frontier and witness-memory helpers."""

from __future__ import annotations

import random
from typing import Any, Dict, List, Sequence, Set, Tuple


def property_lookup(property_set: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    return {
        str(item.get("property_id", "")).strip(): item
        for item in property_set.get("properties", [])
        if isinstance(item, dict) and str(item.get("property_id", "")).strip()
    }


def filter_judgment(judgment: Dict[str, Any], property_ids: Sequence[str]) -> Dict[str, Any]:
    keep = {str(item).strip() for item in property_ids if str(item).strip()}
    if not keep:
        return dict(judgment)
    filtered = dict(judgment)
    filtered["items"] = [dict(item) for item in judgment.get("items", []) if isinstance(item, dict) and str(item.get("property_id", "")).strip() in keep]
    filtered["violated_properties"] = sorted({str(item).strip() for item in judgment.get("violated_properties", []) if str(item).strip() in keep})
    filtered["mrcs"] = [dict(item) for item in judgment.get("mrcs", []) if isinstance(item, dict) and str(item.get("property_id", "")).strip() in keep]
    # Keep diagnostics when filtering archived judgments from earlier versions.
    if "mrc_skipped" in judgment:
        filtered["mrc_skipped"] = [item for item in judgment["mrc_skipped"] if item.get("property_id") in keep]
    filtered["failure_revealing"] = bool(filtered["violated_properties"])
    return filtered


def off_target_violation_ids(judgment: Dict[str, Any], property_id: str, active_property_ids: Sequence[str]) -> List[str]:
    judgment = filter_judgment(judgment, active_property_ids)
    return sorted({str(item).strip() for item in judgment.get("violated_properties", []) if str(item).strip() and str(item).strip() != property_id})


def mrc_signatures_for_property(judgments: Sequence[Dict[str, Any]], property_id: str) -> List[str]:
    from evaluation.mrc import VERSION

    seen = []
    seen_set = set()
    for judgment in judgments:
        for mrc in judgment.get("mrcs", []):
            if mrc.get("replay_version") != VERSION or mrc.get("status") != "verified":
                continue
            if str(mrc.get("property_id", "")).strip() != property_id:
                continue
            signature = str(mrc.get("signature", "")).strip()
            if signature and signature not in seen_set:
                seen.append(signature)
                seen_set.add(signature)
    return seen


def property_revealed(property_id: str, judgments: Sequence[Dict[str, Any]], active_property_ids: Sequence[str]) -> bool:
    for judgment in judgments:
        view = filter_judgment(judgment, active_property_ids)
        if property_id in {str(item).strip() for item in view.get("violated_properties", [])}:
            return True
    return False


def mutation_success(judgment: Dict[str, Any], property_id: str, prior_mrcs: Set[str], active_property_ids: Sequence[str]) -> bool:
    view = filter_judgment(judgment, active_property_ids)
    current = {
        str(item.get("signature", "")).strip()
        for item in view.get("mrcs", [])
        if str(item.get("signature", "")).strip() and str(item.get("property_id", "")).strip() == property_id
    }
    return bool(current - prior_mrcs) or property_id in {str(item).strip() for item in view.get("violated_properties", [])}


def build_frontiers(property_set: Dict[str, Any], corpus: Sequence[Dict[str, Any]], judgments: Sequence[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    tests = {str(item.get("test_id", "")).strip(): item for item in corpus if isinstance(item, dict) and str(item.get("test_id", "")).strip()}
    props = property_lookup(property_set)
    frontiers: Dict[str, List[Dict[str, Any]]] = {prop_id: [] for prop_id in props}
    for judgment in judgments:
        test_id = str(judgment.get("test_id", "")).strip()
        test_case = tests.get(test_id)
        if not test_case:
            continue
        for item in judgment.get("items", []):
            property_id = str(item.get("property_id", "")).strip()
            if not property_id or not bool(item.get("applicable", False)):
                continue
            prop = props.get(property_id, {})
            frontiers.setdefault(property_id, []).append(
                {
                    "test_id": test_id,
                    "test_case": dict(test_case),
                    "judgment_item": dict(item),
                    "label": str(item.get("label", "")).strip(),
                    "audit": dict(item.get("audit", {})) if isinstance(item.get("audit", {}), dict) else {},
                    "off_target_count": len(off_target_violation_ids(judgment, property_id, list(props))),
                    "property_name": str(prop.get("name", "")).strip(),
                    "checker_kind": str(prop.get("checker", {}).get("kind", "")).strip(),
                }
            )
    return frontiers


def _frontier_priority(entry: Dict[str, Any], property_id: str) -> Tuple[int, int, int, int, str]:
    label_rank = {"fail": 0, "unknown": 1, "pass": 2}.get(str(entry.get("label", "")).strip().lower(), 1)
    test_case = entry.get("test_case", {}) if isinstance(entry.get("test_case", {}), dict) else {}
    target_rank = 0 if str(test_case.get("target_property_id", "")).strip() == property_id else 1
    return (target_rank, label_rank, int(entry.get("off_target_count", 0)), len(str(test_case.get("q", ""))), str(test_case.get("test_id", "")))


def select_parent(
    property_record: Dict[str, Any],
    corpus: Sequence[Dict[str, Any]],
    frontiers: Dict[str, List[Dict[str, Any]]],
    rng_seed: int,
    *,
    no_frontier_parent: bool = False,
) -> Dict[str, Any] | None:
    property_id = str(property_record.get("property_id", "")).strip()
    if no_frontier_parent:
        # Only the explicit ablation samples from the target-specific corpus.
        candidates = [item for item in corpus if item.get("target_property_id") == property_id]
        if not candidates:
            return None
        parent = random.Random(rng_seed).choice(candidates)
        return {"parent_test": dict(parent), "frontier_entry": {}, "ranking_score": 0.0}

    entries = frontiers.get(property_id, [])
    if not entries:
        return None
    selected = dict(min(entries, key=lambda item: _frontier_priority(item, property_id)))
    selected["parent_test"] = dict(selected["test_case"])
    selected["ranking_score"] = round(1.0 - (0.05 * int(selected.get("off_target_count", 0))), 6)
    return selected
