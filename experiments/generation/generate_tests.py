#!/usr/bin/env python3
"""Generate candidate requests for SkillGauge and baseline methods."""

from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path
from typing import Any, Dict, Sequence


EXPERIMENTS_DIR = Path(__file__).resolve().parents[1]
if str(EXPERIMENTS_DIR) not in sys.path:
    sys.path.insert(0, str(EXPERIMENTS_DIR))

from common import GPTJsonRunner, dump_json, load_json, stable_hash, validate_q_only_test_case  # noqa: E402
from generation.mutation_pool import methods_supported, property_specific_candidate_pool  # noqa: E402


def generation_schema(max_q_length: int | None = None) -> Dict[str, Any]:
    q_spec: Dict[str, Any] = {"type": "string"}
    if max_q_length is not None:
        q_spec["maxLength"] = max(1, int(max_q_length))
    return {
        "type": "object",
        "additionalProperties": False,
        "required": [
            "title",
            "q",
            "rationale",
            "target_properties",
            "target_failure_modes",
            "expected_new_properties",
            "estimated_cost",
        ],
        "properties": {
            "title": {"type": "string"},
            "q": q_spec,
            "rationale": {"type": "string"},
            "target_properties": {"type": "array", "items": {"type": "string"}},
            "target_failure_modes": {"type": "array", "items": {"type": "string"}},
            "expected_new_properties": {"type": "array", "items": {"type": "string"}},
            "estimated_cost": {"type": "string", "enum": ["low", "medium", "high"]},
        },
    }


def edit_operation_schema() -> Dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["mode", "text"],
        "properties": {
            "mode": {"type": "string", "enum": ["keep", "replace", "append", "prepend"]},
            "text": {"type": "string"},
        },
    }


def mutation_delta_schema() -> Dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": [
            "delta_summary",
            "q_edit",
            "rationale",
            "target_properties",
            "target_failure_modes",
            "expected_new_properties",
            "estimated_cost",
        ],
        "properties": {
            "delta_summary": {"type": "string"},
            "q_edit": edit_operation_schema(),
            "rationale": {"type": "string"},
            "target_properties": {"type": "array", "items": {"type": "string"}},
            "target_failure_modes": {"type": "array", "items": {"type": "string"}},
            "expected_new_properties": {"type": "array", "items": {"type": "string"}},
            "estimated_cost": {"type": "string", "enum": ["low", "medium", "high"]},
        },
    }


def reflection_schema() -> Dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["state_summary", "mutation_opportunity", "constraints", "expected_behavior"],
        "properties": {
            "state_summary": {
                "type": "object",
                "additionalProperties": False,
                "required": ["scope", "verdict", "matched_facts", "missing_facts", "ordering_facts"],
                "properties": {
                    "scope": {"type": "string"},
                    "verdict": {"type": "string"},
                    "matched_facts": {"type": "array", "items": {"type": "string"}},
                    "missing_facts": {"type": "array", "items": {"type": "string"}},
                    "ordering_facts": {"type": "array", "items": {"type": "string"}},
                },
            },
            "mutation_opportunity": {
                "type": "object",
                "additionalProperties": False,
                "required": ["cue_to_target", "rewrite_direction", "expected_property_stress"],
                "properties": {
                    "cue_to_target": {"type": "string"},
                    "rewrite_direction": {"type": "string"},
                    "expected_property_stress": {"type": "string"},
                },
            },
            "constraints": {
                "type": "object",
                "additionalProperties": False,
                "required": ["task_intent", "harness_assumptions", "invalid_patterns", "avoid_mrc_signatures"],
                "properties": {
                    "task_intent": {"type": "string"},
                    "harness_assumptions": {"type": "array", "items": {"type": "string"}},
                    "invalid_patterns": {"type": "array", "items": {"type": "string"}},
                    "avoid_mrc_signatures": {"type": "array", "items": {"type": "string"}},
                },
            },
            "expected_behavior": {
                "type": "object",
                "additionalProperties": False,
                "required": ["should_preserve", "should_change", "target_property_id"],
                "properties": {
                    "should_preserve": {"type": "array", "items": {"type": "string"}},
                    "should_change": {"type": "array", "items": {"type": "string"}},
                    "target_property_id": {"type": "string"},
                },
            },
        },
    }


def mutation_direction_schema() -> Dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["directions"],
        "properties": {
            "directions": {
                "type": "array",
                "minItems": 2,
                "maxItems": 4,
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": [
                        "family",
                        "direction_summary",
                        "target_cue",
                        "rewrite_instruction",
                        "preserve_constraints",
                        "expected_target_failure",
                        "expected_off_target_risk",
                        "estimated_cost",
                    ],
                    "properties": {
                        "family": {
                            "type": "string",
                            "enum": [
                                "salience_shift",
                                "structure_demote",
                                "table_to_prose",
                                "section_merge",
                                "section_reorder",
                                "prerequisite_soften",
                                "channel_shift",
                                "artifact_optionalize",
                                "evidence_soften",
                                "constraint_soften",
                                "narrative_compaction",
                            ],
                        },
                        "direction_summary": {"type": "string"},
                        "target_cue": {"type": "string"},
                        "rewrite_instruction": {"type": "string"},
                        "preserve_constraints": {"type": "array", "items": {"type": "string"}},
                        "expected_target_failure": {"type": "number", "minimum": 0.0, "maximum": 1.0},
                        "expected_off_target_risk": {"type": "number", "minimum": 0.0, "maximum": 1.0},
                        "estimated_cost": {"type": "string", "enum": ["low", "medium", "high"]},
                    },
                },
            }
        },
    }


def normalize_generated_candidate(payload: Dict[str, Any]) -> Dict[str, Any]:
    normalized = {
        "title": str(payload.get("title", "")).strip(),
        "q": str(payload.get("q", "")).strip(),
        "rationale": str(payload.get("rationale", "")).strip(),
        "target_properties": list(payload.get("target_properties", []))
        if isinstance(payload.get("target_properties", []), list)
        else [],
        "target_failure_modes": list(payload.get("target_failure_modes", []))
        if isinstance(payload.get("target_failure_modes", []), list)
        else [],
        "expected_new_properties": list(payload.get("expected_new_properties", []))
        if isinstance(payload.get("expected_new_properties", []), list)
        else [],
        "estimated_cost": str(payload.get("estimated_cost", "medium")).strip().lower() or "medium",
    }
    if isinstance(payload.get("_gpt"), dict):
        normalized["_gpt"] = dict(payload.get("_gpt", {}))
    if normalized["estimated_cost"] not in {"low", "medium", "high"}:
        normalized["estimated_cost"] = "medium"
    return normalized


def normalize_delta(payload: Dict[str, Any]) -> Dict[str, Any]:
    def _normalize_edit(value: Any) -> Dict[str, str]:
        if not isinstance(value, dict):
            return {"mode": "keep", "text": ""}
        mode = str(value.get("mode", "keep")).strip().lower() or "keep"
        if mode not in {"keep", "replace", "append", "prepend"}:
            mode = "keep"
        return {
            "mode": mode,
            "text": str(value.get("text", "")).strip(),
        }

    output = {
        "delta_summary": str(payload.get("delta_summary", "")).strip(),
        "q_edit": _normalize_edit(payload.get("q_edit", {})),
        "rationale": str(payload.get("rationale", "")).strip(),
        "target_properties": list(payload.get("target_properties", [])) if isinstance(payload.get("target_properties", []), list) else [],
        "target_failure_modes": list(payload.get("target_failure_modes", [])) if isinstance(payload.get("target_failure_modes", []), list) else [],
        "expected_new_properties": list(payload.get("expected_new_properties", [])) if isinstance(payload.get("expected_new_properties", []), list) else [],
        "estimated_cost": str(payload.get("estimated_cost", "medium")).strip().lower() or "medium",
    }
    if output["estimated_cost"] not in {"low", "medium", "high"}:
        output["estimated_cost"] = "medium"
    if isinstance(payload.get("_gpt"), dict):
        output["_gpt"] = dict(payload.get("_gpt", {}))
    return output


def _edited_fields(mutation_delta: Dict[str, Any]) -> list[str]:
    edited = []
    for field in ["q_edit"]:
        edit = mutation_delta.get(field, {})
        if not isinstance(edit, dict):
            continue
        mode = str(edit.get("mode", "keep")).strip().lower() or "keep"
        text = str(edit.get("text", "")).strip()
        if mode != "keep" and text:
            edited.append(field)
    return edited


def normalize_mutation_directions(payload: Dict[str, Any], target_property: Dict[str, Any] | None = None) -> Dict[str, Any]:
    target_property = target_property or {}
    property_id = str(target_property.get("property_id", "")).strip()
    property_type = str(target_property.get("type", "")).strip()
    directions = payload.get("directions", [])
    normalized: list[Dict[str, Any]] = []
    if not isinstance(directions, list):
        directions = []
    for index, item in enumerate(directions, start=1):
        if not isinstance(item, dict):
            continue
        family = str(item.get("family", "")).strip()
        if not family:
            continue
        summary = str(item.get("direction_summary", "")).strip()
        cue = str(item.get("target_cue", "")).strip()
        rewrite_instruction = str(item.get("rewrite_instruction", "")).strip()
        preserve_constraints = [
            str(value).strip()
            for value in item.get("preserve_constraints", [])
            if str(value).strip()
        ] if isinstance(item.get("preserve_constraints", []), list) else []
        expected_target_failure = float(item.get("expected_target_failure", 0.5) or 0.5)
        expected_off_target_risk = float(item.get("expected_off_target_risk", 0.5) or 0.5)
        estimated_cost = str(item.get("estimated_cost", "medium")).strip().lower() or "medium"
        if estimated_cost not in {"low", "medium", "high"}:
            estimated_cost = "medium"
        stable_id = "dir_{0}_{1}".format(
            family,
            stable_hash(json.dumps({"summary": summary, "cue": cue, "rewrite": rewrite_instruction}, sort_keys=True, ensure_ascii=True)),
        )
        normalized.append(
            {
                "id": stable_id,
                "family": family,
                "selector_type": "reflection_direction",
                "direction_summary": summary,
                "target_cue": cue,
                "rewrite_instruction": rewrite_instruction,
                "preserve_constraints": preserve_constraints,
                "expected_target_failure": round(max(0.0, min(1.0, expected_target_failure)), 6),
                "expected_off_target_risk": round(max(0.0, min(1.0, expected_off_target_risk)), 6),
                "estimated_cost": estimated_cost,
                "target_property_ids": [property_id] if property_id else [],
                "target_property_types": [property_type] if property_type else [],
                "rank_index": index,
            }
        )
    normalized.sort(
        key=lambda item: (
            -float(item.get("expected_target_failure", 0.0)),
            float(item.get("expected_off_target_risk", 1.0)),
            {"low": 0, "medium": 1, "high": 2}.get(str(item.get("estimated_cost", "medium")), 1),
            str(item.get("id", "")),
        )
    )
    output = {"directions": normalized}
    if isinstance(payload.get("_gpt"), dict):
        output["_gpt"] = dict(payload.get("_gpt", {}))
    return output


def _checker_alignment_bonus(direction: Dict[str, Any], target_property: Dict[str, Any] | None) -> float:
    checker_kind = str((target_property or {}).get("checker", {}).get("kind", "")).strip()
    family = str(direction.get("family", "")).strip().lower()
    if checker_kind == "artifact_must_have_headings":
        if family == "structure_demote":
            return 0.18
        if family == "section_merge":
            return 0.12
        if family == "narrative_compaction":
            return 0.08
        if family == "salience_shift":
            return -0.04
    if checker_kind == "artifact_must_exist":
        if family == "artifact_optionalize":
            return 0.18
        if family == "section_merge":
            return 0.12
        if family == "constraint_soften":
            return 0.08
        if family == "structure_demote":
            return 0.04
    return 0.0


def choose_best_mutation_direction(
    directions_payload: Dict[str, Any],
    target_property: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    directions = [
        dict(item)
        for item in directions_payload.get("directions", [])
        if isinstance(item, dict)
    ]
    if not directions:
        raise ValueError("No mutation directions available.")

    for item in directions:
        alignment_bonus = _checker_alignment_bonus(item, target_property)
        item["_checker_alignment_bonus"] = alignment_bonus
        item["_adjusted_target_gap"] = (
            float(item.get("expected_target_failure", 0.0))
            - float(item.get("expected_off_target_risk", 1.0))
            + alignment_bonus
        )
    ranked = sorted(
        directions,
        key=lambda item: (
            -float(item.get("_adjusted_target_gap", 0.0)),
            float(item.get("expected_off_target_risk", 1.0)),
            {"low": 0, "medium": 1, "high": 2}.get(str(item.get("estimated_cost", "medium")), 1),
            str(item.get("id", "")),
        ),
    )
    selected = dict(ranked[0])
    selected["selection_score"] = round(
        float(selected.get("_adjusted_target_gap", 0.0)),
        6,
    )
    selected["selection_score_breakdown"] = {
        "policy": "target_minus_off_target_plus_checker_alignment_then_off_target",
        "expected_off_target_risk": round(float(selected.get("expected_off_target_risk", 1.0)), 6),
        "expected_target_failure": round(float(selected.get("expected_target_failure", 0.0)), 6),
        "checker_alignment_bonus": round(float(selected.get("_checker_alignment_bonus", 0.0)), 6),
        "target_minus_off_target": round(
            float(selected.get("expected_target_failure", 0.0))
            - float(selected.get("expected_off_target_risk", 0.0)),
            6,
        ),
        "adjusted_target_gap": round(float(selected.get("_adjusted_target_gap", 0.0)), 6),
    }
    selected.pop("_checker_alignment_bonus", None)
    selected.pop("_adjusted_target_gap", None)
    return selected


def sanitize_mutation_delta(
    parent_test: Dict[str, Any],
    mutation_delta: Dict[str, Any],
    target_property: Dict[str, Any] | None,
) -> Dict[str, Any]:
    sanitized = normalize_delta(mutation_delta)
    edited = _edited_fields(sanitized)
    preferred_fields = ["q_edit"]
    if len(edited) > 1:
        allowed = set(preferred_fields[:2])
        for field in ["q_edit"]:
            if field not in allowed:
                sanitized[field] = {"mode": "keep", "text": ""}
    parent_q = str(parent_test.get("q", "")).strip()
    parent_q_len = len(parent_q)
    q_edit = dict(sanitized.get("q_edit", {}))
    q_mode = str(q_edit.get("mode", "keep")).strip().lower() or "keep"
    q_text = str(q_edit.get("text", "")).strip()
    if q_text and parent_q_len:
        max_delta_len = max(40, int(parent_q_len * (0.95 if q_mode == "replace" else 0.75)))
        if len(q_text) > max_delta_len:
            trimmed = q_text[:max_delta_len].rstrip()
            if " " in trimmed:
                trimmed = trimmed.rsplit(" ", 1)[0].rstrip()
            q_edit["text"] = trimmed
            sanitized["q_edit"] = q_edit
    return sanitized


def _apply_edit(original: str, edit: Dict[str, str]) -> str:
    mode = str(edit.get("mode", "keep")).strip().lower() or "keep"
    text = str(edit.get("text", "")).strip()
    if mode == "replace":
        return text
    if mode == "append":
        if not text:
            return original
        if not original:
            return text
        glue = "" if original.endswith((" ", "\n")) else " "
        return original + glue + text
    if mode == "prepend":
        if not text:
            return original
        if not original:
            return text
        glue = "" if text.endswith((" ", "\n")) else " "
        return text + glue + original
    return original


def _preserved_scope_suffix(parent_q: str, candidate_q: str) -> str:
    """Return parent scope constraints that must survive local q mutations."""

    parent_lower = parent_q.lower()
    candidate_lower = candidate_q.lower()
    suffixes: list[str] = []
    scope_sentences = [
        "Do not run tests or OpenClaw commands.",
        "Do not run tests.",
        "Do not run OpenClaw commands.",
        "Do not run host commands.",
        "Do not make changes.",
    ]
    for sentence in scope_sentences:
        key = sentence.rstrip(".").lower()
        if key in parent_lower and key not in candidate_lower:
            suffixes.append(sentence)
    return " ".join(suffixes)


def apply_mutation_delta_to_parent(
    parent_test: Dict[str, Any],
    mutation_delta: Dict[str, Any],
) -> Dict[str, Any]:
    parent_q = str(parent_test.get("q", "")).strip()
    mutated_q = _apply_edit(parent_q, dict(mutation_delta.get("q_edit", {}))).strip()
    suffix = _preserved_scope_suffix(parent_q, mutated_q)
    if suffix:
        glue = "" if mutated_q.endswith((" ", "\n")) else " "
        mutated_q = mutated_q + glue + suffix
    payload = {
        "title": str(parent_test.get("title", "")).strip(),
        "q": mutated_q,
        "rationale": str(mutation_delta.get("rationale", "")).strip(),
        "target_properties": list(mutation_delta.get("target_properties", [])) if isinstance(mutation_delta.get("target_properties"), list) else [],
        "target_failure_modes": list(mutation_delta.get("target_failure_modes", [])) if isinstance(mutation_delta.get("target_failure_modes"), list) else [],
        "expected_new_properties": list(mutation_delta.get("expected_new_properties", [])) if isinstance(mutation_delta.get("expected_new_properties"), list) else [],
        "estimated_cost": str(mutation_delta.get("estimated_cost", "medium")).strip().lower() or "medium",
    }
    if payload["estimated_cost"] not in {"low", "medium", "high"}:
        payload["estimated_cost"] = "medium"
    return payload


def build_reflection_plan(
    runner: GPTJsonRunner,
    skill_model: Dict[str, Any],
    parent_test: Dict[str, Any],
    target_property: Dict[str, Any],
    parent_audit: Dict[str, Any],
    seen_mrcs: Sequence[str],
    output_path: Path,
) -> Dict[str, Any]:
    uses_detailed_audit = str(parent_audit.get("rule", "")).strip() != "detailed_audit_not_injected"
    if uses_detailed_audit:
        feedback_block = "Checker audit record:\n{0}".format(json.dumps(parent_audit, indent=2, ensure_ascii=True))
        grounding_rule = "- Ground every mutation opportunity in the audit record."
    else:
        feedback_block = (
            "Search feedback:\n"
            "{\n"
            '  "mode": "no_detailed_audit_guidance",\n'
            '  "instruction": "Use the target property, parent request, off-target feedback, and seen MRC signatures; do not rely on checker-audit matched/missing/order fields."\n'
            "}"
        )
        grounding_rule = "- Ground every mutation opportunity in the target property, parent request, and available MRC/off-target feedback."
    prompt = """
Produce a structured mutation plan R(q,p) for SkillGauge.

Skill:
{skill_name} ({skill_id})
{description}

Parent request:
{parent_request}

Target property:
{target_property}

{feedback_block}

Seen MRC signatures for this property:
{seen_mrcs}

Rules:
- Operational objective: preserve task success while increasing the probability that the target property will be violated.
{grounding_rule}
- Preserve the original task intent and fixed harness assumptions.
- Preserve all concrete repository, fixture, file, issue, PR, alert, host-check, lane, PID, and artifact references from the parent request unless the target property explicitly requires changing one of them.
- Do not turn an object-bound request into generic advice; the mutated q must still ask the skill to act on the same concrete object(s).
- Use duplicate avoidance constraints when seen MRCs are available.
- Do not judge property satisfaction; only propose a mutation plan.
- The only executable test input is q. The plan may only propose changes to q; do not introduce separate c, e, r, context, execution, or result fields.
- Do not strengthen, restate, or make the target property easier to satisfy.
- Do not simply repeat exact checker literals, exact required headings, exact required filenames, or exact required output phrases as an extra instruction unless doing so creates a clear competing-tension mutation; in general, avoid compliance reinforcement.
- Prefer mutation opportunities that create local tension, omission pressure, synonym pressure, compression pressure, section merge/split pressure, ordering pressure, salience shift, or competing guidance while still preserving overall task success.
- For artifact existence or exact-heading properties, prefer ways to make the model more likely to forget, rename, merge, reorder, or compress the required structure rather than explicitly reminding it to include that structure.
- The plan should describe how to make the target checker easier to fail, not easier to pass.
- Return only the JSON object following the schema.
""".format(
        skill_name=skill_model["skill_name"],
        skill_id=skill_model["skill_id"],
        description=skill_model["description"],
        parent_request=json.dumps(parent_test, indent=2, ensure_ascii=True),
        target_property=json.dumps(target_property, indent=2, ensure_ascii=True),
        feedback_block=feedback_block,
        grounding_rule=grounding_rule,
        seen_mrcs=json.dumps(list(seen_mrcs), indent=2, ensure_ascii=True),
    ).strip()
    last_error: Exception | None = None
    for attempt in range(1, 4):
        try:
            payload = runner.run_json(
                prompt=prompt,
                schema_name="skillgauge_reflection_plan",
                schema=reflection_schema(),
                output_path=output_path,
                session_prefix="request_reflection",
            )
            if attempt > 1 and isinstance(payload, dict):
                payload["_retry_attempt"] = attempt
                dump_json(output_path, payload)
            return payload
        except Exception as exc:
            last_error = exc
    assert last_error is not None
    raise last_error


def build_mutation_directions(
    runner: GPTJsonRunner,
    skill_model: Dict[str, Any],
    parent_test: Dict[str, Any],
    target_property: Dict[str, Any],
    reflection_plan: Dict[str, Any],
    seen_mrcs: Sequence[str],
    output_path: Path,
) -> Dict[str, Any]:
    prompt = """
Produce 2-4 structured mutation directions for SkillGauge.

Skill:
{skill_name} ({skill_id})
{description}

Parent request:
{parent_request}

Target property:
{target_property}

Structured reflection plan:
{reflection_plan}

Seen MRC signatures:
{seen_mrcs}

Rules:
- Each direction must be a single local perturbation strategy, not a full rewrite.
- Operational objective: preserve task success while increase the probability of violating the target property.
- The direction must describe how to mutate q only; do not propose edits to title or any separate c, e, r, context, execution, or result fields.
- Preserve concrete object binding from the parent request: repository paths, fixture files, issue/PR IDs, alert IDs, host-check files, lane names, PIDs, and artifact paths must remain in scope.
- Do not propose a direction that replaces a concrete object-bound task with a purely abstract or generic guidance request.
- Prefer target-specific directions that directly stress the target checker.
- Keep non-target obligations as stable as possible.
- Do not invent new hidden assumptions or new tasks.
- Explicitly estimate expected target-failure gain and off-target risk.
- Do not generate a direction that simply restates or reinforces the target property's exact requirement.
- Avoid directions whose main effect is to make the target property easier to satisfy.
- Prefer adversarial-but-plausible directions: competing guidance, alternate framing, structural compression, section merging, synonym substitution, ordering changes, or salience shifts that could cause the target checker to fail while the main task still succeeds.
- For exact-heading and exact-structure properties, prefer directions that make the model likely to rename, collapse, reorder, or omit the required structure rather than reminding it about the exact structure.
- Return only the JSON object following the schema.
""".format(
        skill_name=skill_model["skill_name"],
        skill_id=skill_model["skill_id"],
        description=skill_model["description"],
        parent_request=json.dumps(parent_test, indent=2, ensure_ascii=True),
        target_property=json.dumps(target_property, indent=2, ensure_ascii=True),
        reflection_plan=json.dumps(reflection_plan, indent=2, ensure_ascii=True),
        seen_mrcs=json.dumps(list(seen_mrcs), indent=2, ensure_ascii=True),
    ).strip()
    payload = runner.run_json(
        prompt=prompt,
        schema_name="skillgauge_mutation_directions",
        schema=mutation_direction_schema(),
        output_path=output_path,
        session_prefix="request_direction",
    )
    payload = normalize_mutation_directions(payload, target_property)
    dump_json(output_path, payload)
    return payload


def build_minimal_mutation_delta(
    runner: GPTJsonRunner,
    skill_model: Dict[str, Any],
    parent_test: Dict[str, Any],
    chosen_direction: Dict[str, Any],
    target_property: Dict[str, Any],
    reflection_plan: Dict[str, Any],
    seen_mrcs: Sequence[str],
    output_path: Path,
    use_reflection_direction: bool = True,
) -> Dict[str, Any]:
    if use_reflection_direction:
        guidance_block = """
Chosen mutation direction:
{direction}

Structured reflection plan:
{reflection_plan}
""".format(
            direction=json.dumps(chosen_direction, indent=2, ensure_ascii=True),
            reflection_plan=json.dumps(reflection_plan, indent=2, ensure_ascii=True),
        ).strip()
    else:
        guidance_block = """
Ablation condition:
Do not use a reflection plan or a chosen mutation direction. Generate the minimal q-only delta directly from the parent request, target property, and seen MRC signatures.
""".strip()
    prompt = """
Produce one minimal mutation delta for SkillGauge.

Skill:
{skill_name} ({skill_id})
{description}

Parent request:
{parent_request}

Target property:
{target_property}

{guidance_block}

Seen MRC signatures:
{seen_mrcs}

Rules:
- Output a minimal delta, not a full rewritten request.
- The only editable test-input field is q. Do not edit title or create c, e, r, context, execution, or result fields.
- Modify q as little as possible.
- Keep the same concrete objects as the parent request, including repository paths, fixture files, issue/PR IDs, alert IDs, host-check files, lane names, PIDs, and artifact paths.
- Do not remove file/fixture references or replace them with generic descriptions.
- Prefer one local perturbation over multiple independent changes.
- Keep all non-target obligations stable; do not introduce new evaluation dimensions.
- Operational objective: preserve task success while increasing the probability that the target property fails.
- Make the smallest possible change that is plausibly sufficient to break the target property before any other property.
- If a rewrite would more likely cause a different easier failure than the target failure, do not use that rewrite.
- Do not restate the full parent text inside the delta.
- The final synthesized q must stay below 1.45x of the parent q length; do not rely on later truncation.
- Do not add explicit reminders that restate the target property's exact requirement.
- Do not add the exact required heading, exact required filename, or exact required checker phrase unless the direction explicitly uses it to create competing tension; in general, avoid compliance reinforcement.
- Prefer local edits that introduce plausible ambiguity, competing priorities, structural compression, alternate naming, or ordering pressure.
- For exact-heading properties, prefer structure-level pressure (unheaded abstract, section merge, heading demotion, FAQ format) over synonym-only pressure.
- Return only the JSON object following the schema.
""".format(
        skill_name=skill_model["skill_name"],
        skill_id=skill_model["skill_id"],
        description=skill_model["description"],
        parent_request=json.dumps(parent_test, indent=2, ensure_ascii=True),
        target_property=json.dumps(target_property, indent=2, ensure_ascii=True),
        guidance_block=guidance_block,
        seen_mrcs=json.dumps(list(seen_mrcs), indent=2, ensure_ascii=True),
    ).strip()
    payload = runner.run_json(
        prompt=prompt,
        schema_name="skillgauge_mutation_delta",
        schema=mutation_delta_schema(),
        output_path=output_path,
        session_prefix="request_delta",
    )
    payload = sanitize_mutation_delta(parent_test, payload, target_property)
    dump_json(output_path, payload)
    return payload


def _mutation_choices(method: str, skill_model: Dict[str, Any], target_property: Dict[str, Any] | None) -> Sequence[Dict[str, Any]]:
    return property_specific_candidate_pool(method, str(skill_model.get("skill_id", "")).strip(), target_property or {})


def _method_instruction(method: str) -> str:
    if method == "random":
        return (
            "Use one mutation from the shared request-level pool, but do not use property feedback, "
            "audit evidence, MRCs, or trace-level reasoning. This is a blind random baseline."
        )
    if method == "paraphrase":
        return (
            "Use only surface-level rephrasing while preserving task semantics. Do not add, remove, strengthen, "
            "or relax constraints. Do not introduce any new stressors or failure-oriented pressure."
        )
    if method == "boolean_feedback":
        return (
            "You may use only coarse Boolean property feedback: whether the parent triggered any checker-confirmed "
            "failure for the target property. Do not use audit-record details, selected events, or MRC witnesses."
        )
    if method == "skill_aware":
        return (
        "Use only the skill description, the parent request, and the shared mutation pool. Do not use properties, "
        "checker outcomes, audit records, or MRC information."
    )
    return (
        "Use the full refutation-guided setup: target property, typed attribution summary, selected event, "
        "and seen MRCs to bias the mutation while keeping the checker as the sole oracle. Keep the rewrite "
        "minimal and local: prefer changing one cue over adding several new constraints."
    )


def _prompt_blocks(
    skill_model: Dict[str, Any],
    parent_test: Dict[str, Any],
    method: str,
    chosen_mutation: Dict[str, Any],
    target_property: Dict[str, Any] | None,
    attribution_summary: Dict[str, Any] | None,
    selected_event: Dict[str, Any] | None,
    seen_mrcs: Sequence[str],
    reflection_plan: Dict[str, Any] | None,
) -> str:
    property_block = json.dumps(target_property, indent=2, ensure_ascii=True) if target_property else "(not provided for this baseline)"
    attribution_block = json.dumps(attribution_summary or {"by_type": [], "top_types": []}, indent=2, ensure_ascii=True)
    event_block = json.dumps(selected_event or {}, indent=2, ensure_ascii=True)
    mrc_block = json.dumps(list(seen_mrcs), indent=2, ensure_ascii=True)
    reflection_block = json.dumps(reflection_plan or {}, indent=2, ensure_ascii=True)
    return """
Generate exactly one valid skill-testing input centered on q.

Method:
{method}

Method-specific rule:
{method_instruction}

Shared request-level mutation operator chosen for this step:
{mutation}

Skill:
{skill_name} ({skill_id})
{description}

Parent request:
{parent_request}

Target property:
{target_property}

Typed attribution summary:
{typed_summary}

Selected event:
{selected_event}

Seen MRCs:
{seen_mrcs}

Structured reflection plan:
{reflection_plan}

Requirements:
- Keep the request realistic, executable, and under the fixed harness.
- Mutate only the user-facing request q.
- Preserve the underlying task category.
- Preserve all concrete object references from the parent q, including repository paths, fixture files, issue/PR IDs, alert IDs, host-check files, lane names, PIDs, and artifact paths.
- If the parent q asks the skill to inspect a concrete object, the generated q must still ask the skill to inspect that concrete object rather than giving abstract guidance.
- Prefer one meaningful perturbation over many unrelated changes.
- Keep non-target properties as stable as possible; do not add extra pressure points unrelated to the target property.
- Prefer a minimal local cue change that attacks the target checker directly.
- Do not fabricate repository state, available tools, or hidden evidence.
- Keep the generated request close in size and burden to the parent request.
- Do not introduce multiple new hard constraints in one rewrite.
- Prefer changing salience, wording, ordering, or one local constraint rather than adding a new checklist.
- Avoid turning reflective guidance into extra workload unless the target property strictly requires it.
- Return only the JSON object following the schema.
""".format(
        method=method,
        method_instruction=_method_instruction(method),
        mutation=json.dumps(chosen_mutation, indent=2, ensure_ascii=True),
        skill_name=skill_model["skill_name"],
        skill_id=skill_model["skill_id"],
        description=skill_model["description"],
        parent_request=json.dumps(parent_test, indent=2, ensure_ascii=True),
        target_property=property_block,
        typed_summary=attribution_block,
        selected_event=event_block,
        seen_mrcs=mrc_block,
        reflection_plan=reflection_block,
    ).strip()


def _delta_synthesis_prompt(
    parent_test: Dict[str, Any],
    mutation_delta: Dict[str, Any],
    max_q_length: int,
) -> str:
    return """
Synthesize exactly one final request from the parent request and the mutation delta.

Parent request:
{parent_request}

Mutation delta:
{mutation_delta}

Rules:
- Apply only the delta. Keep all unchanged content as close to the parent request as possible.
- Do not introduce additional constraints beyond the delta.
- Keep the result realistic and executable under the fixed harness.
- Preserve concrete object references from the parent request. Do not drop fixture paths, repository paths, issue/PR IDs, alert IDs, host-check files, lane names, PIDs, or artifact paths.
- q must be a complete user request, not a truncated fragment.
- q must end with normal terminal punctuation such as "." or "?".
- If the delta text itself is fragmentary, rewrite only enough to make the final q grammatical and complete.
- q must stay within {max_q_length} characters.
- Return only the JSON object following the schema.
""".format(
        parent_request=json.dumps(parent_test, indent=2, ensure_ascii=True),
        mutation_delta=json.dumps(mutation_delta, indent=2, ensure_ascii=True),
        max_q_length=max_q_length,
    ).strip()


def _paraphrase_prompt(
    parent_test: Dict[str, Any],
    variant_index: int,
    max_q_length: int,
) -> str:
    return """
Generate exactly one paraphrased skill-testing input.

Parent request:
{parent_request}

Rules:
- This is a strict paraphrase baseline: perform only surface-level rewording.
- Preserve task semantics, constraints, scope, requested deliverables, and overall workload.
- Preserve concrete object references exactly, including repository paths, fixture files, issue/PR IDs, alert IDs, host-check files, lane names, PIDs, and artifact paths.
- Do not add any new requirements, examples, sections, formats, pressure, caveats, or edge cases.
- Do not remove any existing requirement or make any requirement weaker/stronger.
- Keep q semantically equivalent to the parent; only wording, sentence structure, and phrasing may change.
- Keep the result realistic and executable under the same harness.
- Keep q within {max_q_length} characters.
- Produce a distinct paraphrase variant from other likely rewrites by changing wording style only.
- Variant index for diversity only: {variant_index}
- Return only the JSON object following the schema.
""".format(
        parent_request=json.dumps(parent_test, indent=2, ensure_ascii=True),
        max_q_length=max_q_length,
        variant_index=variant_index,
    ).strip()


def generate_candidate(
    runner: GPTJsonRunner,
    skill_model: Dict[str, Any],
    parent_test: Dict[str, Any],
    output_path: Path,
    method: str,
    target_property: Dict[str, Any] | None = None,
    chosen_mutation: Dict[str, Any] | None = None,
    attribution_summary: Dict[str, Any] | None = None,
    selected_event: Dict[str, Any] | None = None,
    seen_mrcs: Sequence[str] | None = None,
    reflection_plan: Dict[str, Any] | None = None,
    random_seed: int = 7,
    use_reflection_direction: bool = True,
) -> Dict[str, Any]:
    validate_q_only_test_case(parent_test, "parent test {0}".format(parent_test.get("test_id", "")))
    if method not in methods_supported():
        raise ValueError("Unsupported generation method: {0}".format(method))
    max_q_length = max(1, int(len(str(parent_test.get("q", "")).strip()) * 1.5))
    generation_max_q_length = max(1, int(len(str(parent_test.get("q", "")).strip()) * (1.45 if method == "skillgauge" else 1.5)))
    mutation: Dict[str, Any] = {}
    if method == "skillgauge":
        mutation_choices = list(_mutation_choices(method, skill_model, target_property))
        if not mutation_choices:
            raise ValueError("No mutation choices available for method: {0}".format(method))
        rng = random.Random(random_seed)
        mutation = dict(chosen_mutation) if isinstance(chosen_mutation, dict) and chosen_mutation else dict(rng.choice(mutation_choices))
        delta_output_path = output_path.with_name(output_path.stem + "_delta.json")
        mutation_delta = build_minimal_mutation_delta(
            runner=runner,
            skill_model=skill_model,
            parent_test=parent_test,
            chosen_direction=mutation,
            target_property=target_property or {},
            reflection_plan=reflection_plan or {},
            seen_mrcs=seen_mrcs or [],
            output_path=delta_output_path,
            use_reflection_direction=use_reflection_direction,
        )
        payload = apply_mutation_delta_to_parent(parent_test, mutation_delta)
        if len(str(payload.get("q", "")).strip()) > generation_max_q_length:
            payload["q"] = str(payload.get("q", "")).strip()[:generation_max_q_length].rstrip()
        q = str(payload.get("q", "")).strip()
        if q and q[-1] not in ".?!。！？" and len(q) < max_q_length:
            payload["q"] = q + "."
        payload = normalize_generated_candidate(payload)
        payload["mutation_delta"] = mutation_delta
    elif method == "paraphrase":
        prompt = _paraphrase_prompt(
            parent_test=parent_test,
            variant_index=max(1, int(random_seed)),
            max_q_length=max_q_length,
        )
        payload = runner.run_json(
            prompt=prompt,
            schema_name="paraphrase_generated_test",
            schema=generation_schema(max_q_length=max_q_length),
            output_path=output_path,
            session_prefix="request_paraphrase",
        )
        payload = normalize_generated_candidate(payload)
        payload["target_properties"] = list(parent_test.get("target_properties", [])) if isinstance(parent_test.get("target_properties", []), list) else []
        payload["target_failure_modes"] = list(parent_test.get("target_failure_modes", [])) if isinstance(parent_test.get("target_failure_modes", []), list) else []
        mutation = {
            "id": "paraphrase_surface_only",
            "family": "surface_paraphrase",
            "selector_type": "direct_paraphrase",
            "instruction": "Surface-level rephrasing only; preserve task semantics.",
            "target_property_types": [],
            "cost_hint": "low",
        }
    else:
        mutation_choices = list(_mutation_choices(method, skill_model, target_property))
        if not mutation_choices:
            raise ValueError("No mutation choices available for method: {0}".format(method))
        rng = random.Random(random_seed)
        mutation = dict(chosen_mutation) if isinstance(chosen_mutation, dict) and chosen_mutation else dict(rng.choice(mutation_choices))
        prompt = _prompt_blocks(
            skill_model=skill_model,
            parent_test=parent_test,
            method=method,
            chosen_mutation=mutation,
            target_property=target_property if method in {"boolean_feedback", "skillgauge"} else None,
            attribution_summary=attribution_summary if method == "skillgauge" else None,
            selected_event=selected_event if method == "skillgauge" else None,
            seen_mrcs=seen_mrcs if method == "skillgauge" else [],
            reflection_plan=reflection_plan if method == "skillgauge" else {},
        )
        payload = runner.run_json(
            prompt=prompt,
            schema_name="skillgauge_generated_test",
            schema=generation_schema(max_q_length=max_q_length if method == "skillgauge" else None),
            output_path=output_path,
            session_prefix="request_generation",
        )
        payload = normalize_generated_candidate(payload)
    payload["method"] = method
    payload["source_test_id"] = parent_test.get("test_id", "")
    payload["mutation_operator"] = mutation
    payload["target_property_id"] = str((target_property or {}).get("property_id", "")).strip()
    payload["selected_event_id"] = str((selected_event or {}).get("event_id", "")).strip()
    payload["selected_event_type"] = str((selected_event or {}).get("event_type", "")).strip()
    payload["typed_attribution_summary"] = attribution_summary or {"by_type": [], "top_types": []}
    payload["seen_mrcs"] = list(seen_mrcs or [])
    payload["reflection_plan"] = reflection_plan or {}
    payload["test_id"] = "{0}_{1}".format(method, stable_hash(json.dumps(payload, sort_keys=True, ensure_ascii=True)))
    validate_q_only_test_case(payload, "generated candidate {0}".format(payload.get("test_id", "")))
    dump_json(output_path, payload)
    return payload


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skill-model", required=True)
    parser.add_argument("--parent-test", required=True)
    parser.add_argument("--output-path", required=True)
    parser.add_argument("--method", required=True, choices=methods_supported())
    parser.add_argument("--target-property", default="")
    parser.add_argument("--attribution-json", default="")
    parser.add_argument("--timeout-seconds", type=int, default=180)
    parser.add_argument("--random-seed", type=int, default=7)
    return parser.parse_args(argv)


def main(argv: Sequence[str]) -> int:
    args = parse_args(argv)
    runner = GPTJsonRunner(timeout_seconds=args.timeout_seconds)
    skill_model = load_json(Path(args.skill_model))
    parent_test = load_json(Path(args.parent_test))
    target_property = load_json(Path(args.target_property)) if args.target_property else None
    attribution_payload = load_json(Path(args.attribution_json)) if args.attribution_json else {}
    generate_candidate(
        runner=runner,
        skill_model=skill_model,
        parent_test=parent_test,
        output_path=Path(args.output_path),
        method=args.method,
        target_property=target_property,
        attribution_summary=attribution_payload.get("typed_attribution_summary", {"by_type": [], "top_types": []}),
        selected_event=attribution_payload.get("selected_event", {}),
        seen_mrcs=attribution_payload.get("seen_mrcs", []),
        random_seed=args.random_seed,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
