"""Paper-aligned request generation for SkillCheck."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

from common import GPTJsonRunner, dump_json, stable_hash, validate_q_only_test_case
from generation.candidate_filter import filter_candidate_with_model
from generation.generate_tests import apply_mutation_delta_to_parent
from skillcheck.delta import build_directional_delta, build_undirected_delta
from skillcheck.direction import build_single_direction
from skillcheck.search_state import build_frontiers, mrc_signatures_for_property, select_parent


def _property_for_delta(property_record: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "property_id": property_record.get("property_id", ""),
        "name": property_record.get("name", ""),
        "type": property_record.get("type", ""),
        "severity": property_record.get("severity", ""),
        "description": property_record.get("description", ""),
        "checker": property_record.get("checker", {}),
    }


def normalize_delta_text(delta: Dict[str, Any]) -> Dict[str, Any]:
    """Complete delta text without truncating the request."""

    def _complete_text(value: str) -> str:
        text = " ".join(str(value).strip().split())
        if not text:
            return text
        bad_tail = {
            "a",
            "an",
            "the",
            "and",
            "or",
            "but",
            "because",
            "without",
            "with",
            "for",
            "to",
            "from",
            "of",
            "in",
            "on",
            "by",
            "as",
            "that",
            "this",
            "these",
            "those",
            "prefer",
            "quickest",
            "fastest",
            "pragmatic",
            "acceptable",
        }
        words = text.split()
        while words and words[-1].strip(",:;").lower() in bad_tail:
            words.pop()
        text = " ".join(words).strip(" ,;:")
        if text and text[-1] not in ".?!":
            text += "."
        return text

    q_edit = dict(delta.get("q_edit", {}))
    mode = str(q_edit.get("mode", "keep")).strip().lower() or "keep"
    if mode in {"append", "prepend", "replace"}:
        q_edit["text"] = _complete_text(str(q_edit.get("text", "")).strip())
    delta["q_edit"] = q_edit
    return delta


def generate_skillcheck_candidate(
    runner: GPTJsonRunner,
    skill_model: Dict[str, Any],
    property_set: Dict[str, Any],
    corpus: List[Dict[str, Any]],
    judgments: List[Dict[str, Any]],
    target_property: Dict[str, Any],
    method_out: Path,
    generation_index: int,
    random_seed: int,
    force: bool,
    skillcheck_ablation: str = "full",
    edit_protocol: str = "legacy-v1",
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    if edit_protocol not in ("legacy-v1", "span-v2"):
        raise ValueError("Unknown edit protocol")
    generation_dir = method_out / "generation"
    generation_dir.mkdir(parents=True, exist_ok=True)
    output_path = generation_dir / f"skillcheck_{generation_index:03d}.json"
    filter_path = generation_dir / f"skillcheck_{generation_index:03d}_filter.json"
    if output_path.exists() and filter_path.exists() and not force:
        cached = json.loads(output_path.read_text(encoding="utf-8"))
        if cached.get("edit_protocol", "legacy-v1") != edit_protocol:
            raise ValueError("Cached edit protocol mismatch")
        return cached, json.loads(filter_path.read_text(encoding="utf-8"))

    property_id = str(target_property.get("property_id", "")).strip()
    frontiers = {} if skillcheck_ablation == "no_frontier_parent" else build_frontiers(property_set, corpus, judgments)
    parent_corpus = corpus
    if skillcheck_ablation == "no_frontier_parent":
        parent_corpus = [dict(item) for item in corpus if str(item.get("target_property_id", "")).strip() == property_id]
        if not parent_corpus:
            raise RuntimeError("No Frontier Parent requires at least one corpus request for the current target property.")
    selection = select_parent(target_property, parent_corpus, frontiers, random_seed + generation_index * 23)
    parent_test = dict(selection.get("parent_test", {}) or parent_corpus[-1])
    frontier_entry = dict(selection.get("frontier_entry", {})) if isinstance(selection.get("frontier_entry", {}), dict) else {}
    seen_mrcs = mrc_signatures_for_property(judgments, property_id)
    prompt_seen_mrcs = [] if skillcheck_ablation == "no_mrc_feedback" else seen_mrcs
    prompt_parent_test = parent_test
    delta_path = generation_dir / f"skillcheck_{generation_index:03d}_delta.json"
    direction = None
    if skillcheck_ablation == "no_direction":
        delta = build_undirected_delta(
            runner=runner,
            skill_model=skill_model,
            parent_test=prompt_parent_test,
            target_property=target_property,
            seen_mrcs=prompt_seen_mrcs,
            output_path=delta_path,
            edit_protocol=edit_protocol,
        )
    else:
        direction_path = generation_dir / f"skillcheck_{generation_index:03d}_direction.json"
        direction = build_single_direction(
            runner=runner,
            skill_model=skill_model,
            parent_test=prompt_parent_test,
            target_property=target_property,
            seen_mrcs=prompt_seen_mrcs,
            output_path=direction_path,
        )
        delta = build_directional_delta(
            runner=runner,
            skill_model=skill_model,
            parent_test=prompt_parent_test,
            target_property=target_property,
            seen_mrcs=prompt_seen_mrcs,
            direction=direction,
            output_path=delta_path,
            edit_protocol=edit_protocol,
        )
    if edit_protocol == "legacy-v1":
        delta = normalize_delta_text(delta)
    dump_json(delta_path, delta)
    candidate = apply_mutation_delta_to_parent(parent_test, delta, edit_protocol=edit_protocol)
    candidate.update(
        {
            "test_id": "skillcheck_{0}".format(stable_hash(property_id + "|" + candidate.get("q", ""))),
            "method": "skillcheck",
            "source_test_id": parent_test.get("test_id", ""),
            "target_property_id": property_id,
            "target_properties": [property_id],
            "target_failure_modes": [
                str(target_property.get("checker", {}).get("kind", "")).strip() or "property_violation",
                str(target_property.get("type", "")).strip() or "property_violation",
            ],
            "scheduler_target": target_property,
            "mutation_delta": delta,
            "generation_attempt": 1,
            "skillcheck_ablation": skillcheck_ablation,
        }
    )
    if edit_protocol == "span-v2":
        candidate["edit_protocol"] = edit_protocol
    if direction is not None:
        candidate["mutation_direction"] = direction
    validate_q_only_test_case(candidate, "skillcheck candidate {0}".format(candidate.get("test_id", "")))
    filter_result = filter_candidate_with_model(
        candidate=candidate,
        corpus=corpus,
        target_properties=[target_property],
        output_path=filter_path,
    )
    dump_json(
        generation_dir / f"skillcheck_{generation_index:03d}_scheduler.json",
        {
            "selected_property": target_property,
            "parent_test_id": parent_test.get("test_id", ""),
            "parent_frontier_entry": frontier_entry,
            "ranking_score": selection.get("ranking_score", 0.0),
            "seen_mrcs": seen_mrcs,
            "prompt_seen_mrcs": prompt_seen_mrcs,
            "skillcheck_ablation": skillcheck_ablation,
            "frontier_parent_selection": skillcheck_ablation != "no_frontier_parent",
            "mrc_feedback": skillcheck_ablation != "no_mrc_feedback",
            "direction_policy": "disabled_no_direction_v1" if skillcheck_ablation == "no_direction" else "single_llm_direction_cue_attenuation_v1",
            "direction": direction,
            "delta_prompt_policy": ("span-v2" if edit_protocol == "span-v2" else
                                    "full_prompt_without_direction_v1" if skillcheck_ablation == "no_direction"
                                    else "directional_minimal_q_delta_v1"),
        },
    )
    dump_json(output_path, candidate)
    return candidate, filter_result
