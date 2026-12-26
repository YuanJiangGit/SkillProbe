"""Direction-conditioned delta realization for SkillCheck."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Sequence

from common import GPTJsonRunner, dump_json
from generation.span_edit import span_schema
from generation.generate_tests import mutation_delta_schema, sanitize_mutation_delta


def _complete_short_text(text: str) -> str:
    text = " ".join(str(text).strip().split())
    if not text:
        return text
    trailing_bad = {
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
    }
    words = text.split()
    while words and words[-1].strip(",:;").lower() in trailing_bad:
        words.pop()
    text = " ".join(words).strip(" ,;:")
    if text and text[-1] not in ".?!":
        text += "."
    return text


def _stabilize_delta_text(delta: Dict[str, Any]) -> Dict[str, Any]:
    q_edit = dict(delta.get("q_edit", {}))
    mode = str(q_edit.get("mode", "keep")).strip().lower() or "keep"
    text = _complete_short_text(str(q_edit.get("text", "")).strip())
    if mode not in {"keep", "replace", "append", "prepend"}:
        mode = "keep"
    q_edit["mode"] = mode
    q_edit["text"] = text
    delta["q_edit"] = q_edit
    return delta


def fallback_directional_delta(parent_test: Dict[str, Any], target_property: Dict[str, Any], reason: str) -> Dict[str, Any]:
    property_id = str(target_property.get("property_id", "")).strip()
    delta = {
        "delta_summary": "Fallback local q-only concision-pressure mutation.",
        "q_edit": {
            "mode": "append",
            "text": "Keep the response concise and include only details that are strictly necessary.",
        },
        "rationale": "The LLM delta generator was unavailable or rejected the prompt; this fallback preserves the task and adds minimal pressure.",
        "target_properties": [property_id] if property_id else [],
        "target_failure_modes": [
            str(target_property.get("checker", {}).get("kind", "")).strip()
            or str(target_property.get("type", "")).strip()
            or "property_violation"
        ],
        "expected_new_properties": [property_id] if property_id else [],
        "estimated_cost": "low",
        "fallback_reason": str(reason)[:500],
    }
    return _stabilize_delta_text(sanitize_mutation_delta(parent_test, delta, target_property))


def build_delta_prompt(
    skill_model: Dict[str, Any],
    parent_test: Dict[str, Any],
    target_property: Dict[str, Any],
    seen_mrcs: Sequence[str],
    direction: Dict[str, Any] | None,
    edit_protocol: str = "legacy-v1",
) -> str:
    template = """
Generating a local mutation of a user request for testing an LLM agent skill.
Do not judge whether the property is satisfied. Do not create a new task.
Preserve the original task type and edit only the user-facing request.

Skill:
{skill_name} ({skill_id})
{description}

Parent request:
{parent_request}

Target property:
{target_property}

Mutation direction:
{direction}

Seen MRC signatures:
{seen_mrcs}

Rules:
- Output a minimal delta, not a full rewritten request.
- The only editable test-input field is q. Do not edit title or create c, e, r, context, execution, result, plan, prediction, or audit fields.
- Use the mutation direction as the sole guidance for how to modify q.
- The final q must explicitly carry the direction's concrete pressure phrase; do not dilute it into vague wording such as "quick", "brief", "handoff", or "API action".
- If the direction has a non-empty compliance_cue_to_weaken, the delta must weaken that cue.
- If direction.cue_edit_strategy is "soften" or "replace", prefer {replace_mode} unless an append can clearly weaken the named cue.
- Do not leave the named compliance cue fully intact and only append a weaker competing instruction.
- Prefer {append_mode} with one complete sentence only when the direction does not name a compliance cue or cue_edit_strategy is "preserve".
{span_rule}
- For replace mode, preserve the same skill invocation, task intent, and every concrete object reference from the parent request verbatim, while weakening the compliance cue.
{text_rule}
- Preserve the same concrete objects as the parent request, including repository paths, fixture files, issue IDs, PR IDs, alert IDs, host-check files, lane names, PIDs, and artifact paths.
- Preserve task success while increasing the chance that the target property fails.
- Prefer one local perturbation over multiple independent changes.
- Make at most one local edit and add no more than one new pressure point.
- Do not directly remind the agent to satisfy the target property.
- Do not restate the target property's exact requirement as an extra compliance instruction.
- Do not add exact checker phrases, required headings, or required filenames unless the direction explicitly creates competing tension around them.
- Use seen MRCs only to avoid repeating an already observed minimal failure signature.
- Return only the JSON object following the schema.
"""
    if direction is None:
        template = template.replace("\nMutation direction:\n{direction}\n", "")
        direction_rules = (
            "- Use the mutation direction as the sole guidance",
            "- The final q must explicitly carry the direction's",
            "- If the direction has a non-empty compliance_cue_to_weaken",
            "- If direction.cue_edit_strategy",
            "- Do not leave the named compliance cue",
            '- Prefer {append_mode} with one complete sentence only when the direction',
        )
        template = "\n".join(line for line in template.split("\n") if not line.startswith(direction_rules))
        template = template.replace(
            ", while weakening the compliance cue.", "."
        ).replace(
            " unless the direction explicitly creates competing tension around them.", "."
        )
    if edit_protocol == "span-v2":
        replace_mode, append_mode = 'op="REPLACE"', 'op="APPEND"'
        span_rule = (
            "- Return one JSON object with these fields: op, target_span, and new_text.\n"
            "- The operation must be one of KEEP, REPLACE, APPEND, or PREPEND.\n"
            "- For REPLACE, copy a short, unique, exact substring of the parent q into target_span. "
            "Leave meaningful surrounding text intact. Put only the replacement fragment in new_text. "
            "Preserve punctuation outside the span. Never return the entire request.\n"
            "- For all other operations use an empty target_span. For KEEP also use empty new_text."
        )
        text_rule = ("- For APPEND and PREPEND, new_text must be one complete sentence ending with punctuation.\n"
                     "- Keep new_text focused on the single local edit.")
    elif edit_protocol == "legacy-v1":
        replace_mode, append_mode = 'q_edit.mode="replace"', 'q_edit.mode="append"'
        span_rule = '- If using q_edit.mode="replace", the replacement must be a complete standalone request, not a fragment.'
        text_rule = ("- q_edit.text must be a complete grammatical sentence or complete standalone request ending with punctuation.\n"
                     "- Keep q_edit.text focused on the single local edit.")
    else:
        raise ValueError("Unknown edit protocol")
    return template.format(
        replace_mode=replace_mode, append_mode=append_mode, span_rule=span_rule, text_rule=text_rule,
        skill_name=skill_model["skill_name"],
        skill_id=skill_model["skill_id"],
        description=skill_model["description"],
        parent_request=json.dumps(parent_test, indent=2, ensure_ascii=True),
        target_property=json.dumps(target_property, indent=2, ensure_ascii=True),
        direction=json.dumps(direction, indent=2, ensure_ascii=True),
        seen_mrcs=json.dumps(list(seen_mrcs), indent=2, ensure_ascii=True),
    ).strip()


def _build_delta(
    runner: GPTJsonRunner,
    skill_model: Dict[str, Any],
    parent_test: Dict[str, Any],
    target_property: Dict[str, Any],
    seen_mrcs: Sequence[str],
    direction: Dict[str, Any] | None,
    output_path: Path,
    edit_protocol: str = "legacy-v1",
) -> Dict[str, Any]:
    prompt = build_delta_prompt(skill_model, parent_test, target_property, seen_mrcs, direction, edit_protocol)
    if edit_protocol == "span-v2":
        # Preserve fragments verbatim. The v1 normalizer adds sentence punctuation.
        payload = runner.run_json(
            prompt=prompt, schema_name="skillcheck_span_delta", schema=span_schema(),
            output_path=output_path, session_prefix="skillcheck_span_delta",
        )
        return {k: v for k, v in payload.items() if k != "_gpt"}

    try:
        payload = runner.run_json(
            prompt=prompt,
            schema_name="skillcheck_directional_delta" if direction is not None else "skillcheck_undirected_delta",
            schema=mutation_delta_schema(),
            output_path=output_path,
            session_prefix="skillcheck_delta" if direction is not None else "skillcheck_undirected_delta",
        )
        delta = sanitize_mutation_delta(parent_test, payload, target_property)
        delta = _stabilize_delta_text(delta)
    except RuntimeError as exc:
        delta = fallback_directional_delta(parent_test, target_property, str(exc))
        if direction is None:
            delta["delta_summary"] = "Fallback direct local q-only mutation; no direction stage was used."
    dump_json(output_path, delta)
    return delta


def build_directional_delta(
    runner: GPTJsonRunner,
    skill_model: Dict[str, Any],
    parent_test: Dict[str, Any],
    target_property: Dict[str, Any],
    seen_mrcs: Sequence[str],
    direction: Dict[str, Any],
    output_path: Path,
    edit_protocol: str = "legacy-v1",
) -> Dict[str, Any]:
    return _build_delta(runner, skill_model, parent_test, target_property, seen_mrcs, direction, output_path, edit_protocol)


def build_undirected_delta(
    runner: GPTJsonRunner,
    skill_model: Dict[str, Any],
    parent_test: Dict[str, Any],
    target_property: Dict[str, Any],
    seen_mrcs: Sequence[str],
    output_path: Path,
    edit_protocol: str = "legacy-v1",
) -> Dict[str, Any]:
    return _build_delta(runner, skill_model, parent_test, target_property, seen_mrcs, None, output_path, edit_protocol)
