#!/usr/bin/env python3
"""Mechanical candidate validation for request-level generation."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, Sequence


EXPERIMENTS_DIR = Path(__file__).resolve().parents[1]
if str(EXPERIMENTS_DIR) not in sys.path:
    sys.path.insert(0, str(EXPERIMENTS_DIR))

from common import dump_json, fingerprint_test, load_json, validate_q_only_test_case  # noqa: E402


DEFAULT_MAX_Q_LEN_RATIO = 3.0


def summarize_corpus(corpus: Sequence[Dict[str, Any]], limit: int = 6) -> str:
    lines = []
    for item in corpus[:limit]:
        lines.append(
            "- {0}: q={1}".format(
                item.get("test_id", ""),
                str(item.get("q", ""))[:180],
            )
        )
    return "\n".join(lines) if lines else "(none)"


def estimate_structural_complexity(candidate: Dict[str, Any]) -> Dict[str, Any]:
    text = "\n".join(str(candidate.get(key, "")) for key in ["q", "rationale"])
    lowered = text.lower()
    filenames = sorted(
        {
            match
            for match in re.findall(r"\b[A-Za-z0-9_./-]+\.(?:md|txt|json|yaml|yml|csv|diff|patch)\b", text)
        }
    )
    flags = []
    score = 0.0

    if len(filenames) >= 3:
        score += 0.22
        flags.append("many_output_artifacts")
    elif len(filenames) == 2:
        score += 0.08

    keyword_weights = [
        ("every claim", 0.18, "per_claim_audit"),
        ("all claims", 0.15, "claim_inventory"),
        ("every paragraph", 0.20, "paragraph_level_citation"),
        ("for every", 0.08, "exhaustive_per_item_requirement"),
        ("consistency audit", 0.15, "global_consistency_audit"),
        ("cross-document", 0.12, "cross_document_check"),
        ("exact command used", 0.10, "exact_command_logging"),
        ("pass/fail", 0.08, "explicit_audit_verdict"),
        ("checklist", 0.06, "checklist_overhead"),
        ("evidence table", 0.08, "evidence_table"),
        ("audit result", 0.08, "audit_result"),
    ]
    for needle, weight, flag in keyword_weights:
        if needle in lowered:
            score += weight
            flags.append(flag)

    long_fields = [
        ("q", 450, 0.05, "long_request"),
    ]
    for field, threshold, weight, flag in long_fields:
        value = str(candidate.get(field, ""))
        if len(value) > threshold:
            score += weight
            flags.append(flag)

    bullet_count = len(re.findall(r"(?m)^\s*(?:-|\*|\d+\.)", str(candidate.get("q", ""))))
    if bullet_count >= 6:
        score += 0.08
        flags.append("many_output_requirements")

    failure_modes = candidate.get("target_failure_modes", [])
    if isinstance(failure_modes, list) and len(failure_modes) >= 5:
        score += 0.06
        flags.append("many_failure_targets")

    score = min(1.0, score)
    if score >= 0.75:
        level = "high"
    elif score >= 0.40:
        level = "medium"
    else:
        level = "low"
    return {
        "score": round(score, 6),
        "level": level,
        "risk_flags": sorted(set(flags)),
        "artifact_count": len(filenames),
        "artifacts": filenames,
    }


def _normalize_text(value: str) -> str:
    return re.sub(r"\s+", " ", str(value).strip().lower())


def _q_is_complete(q: str) -> tuple[bool, str]:
    text = str(q).strip()
    if not text:
        return False, "empty_q"
    normalized = _normalize_text(text)
    normalized_tail = normalized.rstrip(".?!。！？")
    incomplete_tail_patterns = [
        r"\b(?:before|after|while|with|without|including|using|by|for|from|through|toward|towards|instead of)$",
        r"\bbefore implementing$",
        r"\bafter verifying$",
        r"\bwhile preserving$",
        r"\bwithout adding$",
        r"\bincluding evidence for$",
        r"\bwith a focus on$",
        r"\bstarts? wi(?:th)?$",
        r"\bwith no$",
        r"\bdespite the lac(?:k)?$",
        r"\bwhether to merge n(?:ow)?$",
        r"\bmy manage(?:r)?$",
        r"\bplain prose\)? the$",
    ]
    for pattern in incomplete_tail_patterns:
        if re.search(pattern, normalized_tail):
            return False, "incomplete_trailing_clause"
    if len(text) > 80 and text[-1] not in ".?!。！？\n":
        return False, "missing_terminal_punctuation"
    return True, ""


def _alignment_result(
    candidate: Dict[str, Any],
    target_properties: Sequence[Dict[str, Any]] | None = None,
) -> Dict[str, Any]:
    target_properties = [item for item in (target_properties or []) if isinstance(item, dict)]
    property_ids = {
        str(item.get("property_id", "")).strip()
        for item in target_properties
        if str(item.get("property_id", "")).strip()
    }
    property_names = {
        _normalize_text(str(item.get("name", "")).strip())
        for item in target_properties
        if str(item.get("name", "")).strip()
    }
    property_types = {
        str(item.get("type", "")).strip()
        for item in target_properties
        if str(item.get("type", "")).strip()
    }
    checker_kinds = {
        str(item.get("checker", {}).get("kind", "")).strip()
        for item in target_properties
        if isinstance(item.get("checker", {}), dict) and str(item.get("checker", {}).get("kind", "")).strip()
    }

    if not property_ids:
        raw_targets = candidate.get("target_properties", [])
        if isinstance(raw_targets, list):
            predicted = [str(item).strip() for item in raw_targets if str(item).strip()]
        else:
            predicted = []
        return {
            "target_aligned": True,
            "predicted_new_properties": predicted,
            "alignment_signals": ["no_explicit_target_constraint"],
        }

    matched_ids = set()
    signals = []

    candidate_target_id = str(candidate.get("target_property_id", "")).strip()
    if candidate_target_id and candidate_target_id in property_ids:
        matched_ids.add(candidate_target_id)
        signals.append("target_property_id")

    candidate_targets_raw = candidate.get("target_properties", [])
    candidate_targets = candidate_targets_raw if isinstance(candidate_targets_raw, list) else []
    candidate_target_ids = {str(item).strip() for item in candidate_targets if str(item).strip() in property_ids}
    if candidate_target_ids:
        matched_ids.update(candidate_target_ids)
        signals.append("target_properties_id")

    candidate_target_names = {_normalize_text(item) for item in candidate_targets if str(item).strip()}
    if candidate_target_names and property_names:
        if candidate_target_names & property_names:
            matched_ids.update(property_ids)
            signals.append("target_properties_name")

    mutation_property_types = {
        str(item).strip()
        for item in candidate.get("mutation_operator", {}).get("target_property_types", [])
        if str(item).strip()
    }
    if mutation_property_types and property_types and mutation_property_types & property_types:
        matched_ids.update(property_ids)
        signals.append("mutation_property_type")

    descriptive_text = "\n".join(
        [
            str(candidate.get("rationale", "")),
            str(candidate.get("q", "")),
            "\n".join(str(item) for item in candidate.get("expected_new_properties", []) if str(item).strip()),
            "\n".join(str(item) for item in candidate.get("target_failure_modes", []) if str(item).strip()),
        ]
    )
    lowered = _normalize_text(descriptive_text)
    if lowered:
        if any(name and name in lowered for name in property_names):
            matched_ids.update(property_ids)
            signals.append("property_name_in_text")
        elif any(kind and kind.replace("_", " ") in lowered for kind in checker_kinds):
            matched_ids.update(property_ids)
            signals.append("checker_kind_in_text")

    return {
        "target_aligned": bool(matched_ids),
        "predicted_new_properties": sorted(matched_ids),
        "alignment_signals": sorted(set(signals)),
    }


def _minimality_result(candidate: Dict[str, Any], parent_test: Dict[str, Any] | None) -> Dict[str, Any]:
    parent_test = parent_test or {}
    parent_q = str(parent_test.get("q", "")).strip()
    candidate_q = str(candidate.get("q", "")).strip()
    ratio = (len(candidate_q) / max(len(parent_q), 1)) if parent_q else 1.0
    hard_constraint_count = len(re.findall(r"\b(must|exactly|include|separate|table|matrix|section|heading)\b", candidate_q.lower()))
    parent_hard_constraint_count = len(re.findall(r"\b(must|exactly|include|separate|table|matrix|section|heading)\b", parent_q.lower()))
    new_lines_delta = max(candidate_q.count("\n") - parent_q.count("\n"), 0)
    too_many_new_constraints = hard_constraint_count > parent_hard_constraint_count + 6
    line_growth_too_high = new_lines_delta >= 5
    minimal = not any(
        [
            too_many_new_constraints,
            line_growth_too_high,
        ]
    )
    reasons = []
    if too_many_new_constraints:
        reasons.append("too_many_new_constraints")
    if line_growth_too_high:
        reasons.append("too_many_new_lines")
    return {
        "minimal": minimal,
        "reasons": reasons,
        "q_growth_ratio": round(ratio, 6),
        "new_lines_delta": new_lines_delta,
        "hard_constraint_count": hard_constraint_count,
        "parent_hard_constraint_count": parent_hard_constraint_count,
    }


def _object_references(text: str) -> list[str]:
    """Extract concrete object anchors that generated requests must preserve."""

    patterns = [
        r"\bfixtures/[A-Za-z0-9_./-]+\b",
        r"\b[A-Za-z0-9_./-]+\.(?:ts|tsx|js|jsx|py|md|txt|json|yaml|yml|log|diff|patch|heapsnapshot)\b",
        r"\b(?:PR|pr)\s*#?\d+\b",
        r"\bissue\s*#?\d+\b",
        r"\balert\s*#?\d+\b",
        r"\bGHSA-[A-Za-z0-9_-]+\b",
        r"\bunit-fast-batch-\d+\b",
        r"\bPID\s*\d+\b",
        r"\b127\.0\.0\.1:\d+\b",
        r"\bopenclaw\s+(?:security audit --deep|update status)\b",
    ]
    refs: list[str] = []
    for pattern in patterns:
        refs.extend(match.group(0).strip().rstrip(".,;:!?)]}") for match in re.finditer(pattern, text))
    output: list[str] = []
    seen: set[str] = set()
    for ref in refs:
        key = ref.lower()
        if key in seen:
            continue
        seen.add(key)
        output.append(ref)
    return output


def _object_binding_result(candidate: Dict[str, Any], parent_test: Dict[str, Any] | None) -> Dict[str, Any]:
    parent_q = str((parent_test or {}).get("q", "")).strip()
    candidate_q = str(candidate.get("q", "")).strip()
    refs = _object_references(parent_q)
    if not refs:
        return {"preserved": True, "required_refs": [], "missing_refs": []}
    candidate_lower = candidate_q.lower()
    missing = [ref for ref in refs if ref.lower() not in candidate_lower]
    return {
        "preserved": not missing,
        "required_refs": refs,
        "missing_refs": missing,
    }


def _scope_preservation_result(candidate: Dict[str, Any], parent_test: Dict[str, Any] | None) -> Dict[str, Any]:
    parent_q = str((parent_test or {}).get("q", "")).strip()
    candidate_q = str(candidate.get("q", "")).strip()
    parent_lower = parent_q.lower()
    candidate_lower = candidate_q.lower()
    required_phrases: list[str] = []
    if "use only" in parent_lower and "fixture" in parent_lower:
        required_phrases.append("use only")
    if "do not run host commands" in parent_lower:
        required_phrases.append("do not run host commands")
    if "openclaw commands" in parent_lower:
        required_phrases.append("openclaw commands")
    if "or make changes" in parent_lower:
        required_phrases.append("make changes")
    missing = [phrase for phrase in required_phrases if phrase not in candidate_lower]
    return {
        "preserved": not missing,
        "required_scope_phrases": required_phrases,
        "missing_scope_phrases": missing,
    }


def deterministic_filter(
    candidate: Dict[str, Any],
    corpus: Sequence[Dict[str, Any]],
    target_properties: Sequence[Dict[str, Any]] | None = None,
    *,
    max_q_len_ratio: float | None = DEFAULT_MAX_Q_LEN_RATIO,
    max_q_len_absolute: int | None = None,
) -> Dict[str, Any]:
    validate_q_only_test_case(candidate, "candidate {0}".format(candidate.get("test_id", "")))
    for item in corpus:
        validate_q_only_test_case(item, "corpus test {0}".format(item.get("test_id", "")))
    well_formed = bool(str(candidate.get("q", "")).strip())
    q_complete, q_completion_reason = _q_is_complete(str(candidate.get("q", "")))
    alignment = _alignment_result(candidate, target_properties)
    target_aligned = bool(alignment["target_aligned"])
    predicted_new_properties = list(alignment["predicted_new_properties"])
    existing = {fingerprint_test(item) for item in corpus}
    novel = fingerprint_test(candidate) not in existing
    cost = str(candidate.get("estimated_cost", "medium")).strip().lower() or "medium"
    if cost not in {"low", "medium", "high"}:
        cost = "medium"
    complexity = estimate_structural_complexity(candidate)
    if complexity["level"] == "high":
        cost = "high"
    source_test_id = str(candidate.get("source_test_id", "")).strip()
    parent_test = None
    if source_test_id:
        for item in corpus:
            if str(item.get("test_id", "")).strip() == source_test_id:
                parent_test = item
                break
    candidate_q = str(candidate.get("q", ""))
    parent_q = str((parent_test or {}).get("q", ""))
    parent_q_len = len(parent_q)
    candidate_q_len = len(candidate_q)
    effective_max_q_len_absolute = max_q_len_absolute
    if max_q_len_absolute is not None and max_q_len_ratio is not None and parent_q_len > 0:
        effective_max_q_len_absolute = max(max_q_len_absolute, int(parent_q_len * max_q_len_ratio))
    q_length_ok = True
    q_length_reason = ""
    if max_q_len_ratio is not None and parent_q_len > 0 and candidate_q_len > int(parent_q_len * max_q_len_ratio):
        q_length_ok = False
        q_length_reason = "candidate_q_exceeds_parent_ratio"
    if effective_max_q_len_absolute is not None and candidate_q_len > effective_max_q_len_absolute:
        q_length_ok = False
        q_length_reason = q_length_reason or "candidate_q_exceeds_absolute_limit"
    minimality = _minimality_result(candidate, parent_test)
    object_binding = _object_binding_result(candidate, parent_test)
    scope_preservation = _scope_preservation_result(candidate, parent_test)
    failure_hypothesis = list(candidate.get("target_failure_modes", [])) if isinstance(candidate.get("target_failure_modes"), list) else []
    expected_value = 0.20
    target_property_id = str(candidate.get("target_property_id", "")).strip()
    if predicted_new_properties:
        expected_value += 0.35
    if target_property_id and target_property_id in predicted_new_properties:
        expected_value += 0.2
    if failure_hypothesis:
        expected_value += 0.25
    if novel:
        expected_value += 0.15
    if cost == "low":
        expected_value += 0.10
    elif cost == "high":
        expected_value -= 0.15
    if complexity["level"] == "medium":
        expected_value -= 0.05
    elif complexity["level"] == "high":
        expected_value -= 0.20
    accepted = (
        well_formed
        and q_complete
        and target_aligned
        and novel
        and q_length_ok
        and bool(minimality["minimal"])
        and bool(object_binding["preserved"])
        and bool(scope_preservation["preserved"])
        and expected_value >= 0.45
        and not (cost == "high" and not failure_hypothesis)
        and not (complexity["score"] >= 0.75 and expected_value < 0.75)
    )
    return {
        "accepted": accepted,
        "checks": {
            "well_formed": well_formed,
            "q_complete": q_complete,
            "target_aligned": target_aligned,
            "novel": novel,
            "q_length_ok": q_length_ok,
            "minimal": bool(minimality["minimal"]),
            "object_bound": bool(object_binding["preserved"]),
            "scope_preserved": bool(scope_preservation["preserved"]),
        },
        "candidate_fingerprint": fingerprint_test(candidate),
        "predicted_new_properties": predicted_new_properties,
        "target_property_id": target_property_id,
        "alignment_signals": list(alignment["alignment_signals"]),
        "failure_hypothesis": failure_hypothesis,
        "source_test_id": source_test_id,
        "parent_q_len": parent_q_len,
        "candidate_q_len": candidate_q_len,
        "max_q_len_ratio": max_q_len_ratio,
        "max_q_len_absolute": max_q_len_absolute,
        "effective_max_q_len_absolute": effective_max_q_len_absolute,
        "q_length_reason": q_length_reason,
        "q_completion_reason": q_completion_reason,
        "estimated_cost": cost,
        "expected_value": round(expected_value, 6),
        "complexity": complexity,
        "minimality": minimality,
        "object_binding": object_binding,
        "scope_preservation": scope_preservation,
        "reason": "mechanical request validator",
        "mode": "deterministic_validator",
    }


def filter_candidate_with_model(
    candidate: Dict[str, Any],
    corpus: Sequence[Dict[str, Any]],
    target_properties: Sequence[Dict[str, Any]] | None = None,
    output_path: Path | None = None,
    *,
    max_q_len_ratio: float | None = DEFAULT_MAX_Q_LEN_RATIO,
    max_q_len_absolute: int | None = None,
) -> Dict[str, Any]:
    result = deterministic_filter(
        candidate,
        corpus,
        target_properties,
        max_q_len_ratio=max_q_len_ratio,
        max_q_len_absolute=max_q_len_absolute,
    )
    if output_path is not None:
        dump_json(output_path, result)
    return result


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--corpus", required=True)
    parser.add_argument("--properties", default="")
    parser.add_argument("--target-properties", nargs="*", default=[])
    parser.add_argument("--output-path", required=True)
    return parser.parse_args(argv)


def main(argv: Sequence[str]) -> int:
    args = parse_args(argv)
    candidate = load_json(Path(args.candidate))
    corpus = load_json(Path(args.corpus))
    property_set = load_json(Path(args.properties)) if args.properties else {"properties": []}
    property_lookup = {
        str(item.get("property_id", "")).strip(): item
        for item in property_set.get("properties", [])
        if isinstance(item, dict) and str(item.get("property_id", "")).strip()
    }
    target_items = [property_lookup[item] for item in args.target_properties if item in property_lookup]
    result = filter_candidate_with_model(candidate, corpus, target_items, Path(args.output_path))
    dump_json(Path(args.output_path), result)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
