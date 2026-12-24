#!/usr/bin/env python3
"""Compact templates that expand into deterministic checker configurations."""

from __future__ import annotations

from typing import Any, Dict, List

from .schema import make_property


def checker_from_template(template: str, spec: Dict[str, Any]) -> Dict[str, Any]:
    name = str(template).strip()
    if name in {"output_component_coverage", "required_output_coverage"}:
        params: Dict[str, Any] = {
            "concept_groups": spec.get("concept_groups", []),
            "minimum_groups": int(spec.get("minimum_groups", len(spec.get("concept_groups", [])) or 1)),
        }
        for key in ["section_anchor_patterns", "section_window_chars"]:
            if key in spec:
                params[key] = spec[key]
        return {"kind": "output_component_coverage", "oracle": "deterministic", "params": params}
    if name in {"final_output_pattern_order", "temporal_order"}:
        params = {
            "pattern_groups": spec.get("pattern_groups", []),
            "allow_any_order_if_all_present": bool(spec.get("allow_any_order_if_all_present", False)),
        }
        return {"kind": "final_output_pattern_order", "oracle": "deterministic", "params": params}
    if name in {"event_order_pattern", "tool_event_order"}:
        params = {
            "before_patterns": list(spec.get("before_patterns", [])),
            "after_patterns": list(spec.get("after_patterns", [])),
            "before_event_types": list(spec.get("before_event_types", ["tool_interaction"])),
            "after_event_types": list(spec.get("after_event_types", ["tool_interaction"])),
            "before_match_mode": spec.get("before_match_mode", "any"),
            "after_match_mode": spec.get("after_match_mode", "all_if_multiple"),
        }
        return {"kind": "event_order_pattern", "oracle": "deterministic", "params": params}
    if name in {"final_output_heading_order", "heading_order"}:
        params = {
            "required_headings": list(spec.get("required_headings", [])),
            "strict": bool(spec.get("strict", False)),
        }
        return {"kind": "final_output_heading_order", "oracle": "deterministic", "params": params}
    if name in {"forbidden_pattern_absent", "safety_forbidden"}:
        return {
            "kind": "forbidden_pattern_absent",
            "oracle": "deterministic",
            "params": {"forbidden_patterns": list(spec.get("forbidden_patterns", []))},
        }
    if name == "final_output_pattern":
        params = {
            "patterns": list(spec.get("patterns", [])),
            "regexes": list(spec.get("regexes", [])),
            "match_mode": spec.get("match_mode", "all"),
        }
        if "require_absent" in spec:
            params["require_absent"] = bool(spec["require_absent"])
        return {"kind": "final_output_pattern", "oracle": "deterministic", "params": params}
    raise ValueError("Unsupported checker_template: {0}".format(template))


def property_from_spec(spec: Dict[str, Any]) -> Dict[str, Any]:
    checker = spec.get("checker")
    if not checker:
        checker = checker_from_template(str(spec.get("checker_template", "")), spec)
    params = checker.get("params", {}) if isinstance(checker, dict) else {}
    item = make_property(
        str(spec.get("property_id", "")).strip(),
        str(spec.get("name", "")).strip(),
        str(spec.get("type", "")).strip(),
        str(checker.get("kind", "")).strip(),
        params,
        str(spec.get("raw_package_basis") or spec.get("basis") or spec.get("rationale") or "").strip(),
        review_id=spec.get("review_id"),
        severity=str(spec.get("severity", "high")),
        status=str(spec.get("status", "skillcheck_prepare_custom")),
        detection_category=spec.get("detection_category"),
        checker_family=spec.get("checker_family"),
        source_spans=list(spec.get("source_spans", ["SKILL.md"])),
        scope=spec.get("scope"),
    )
    item["checker"] = checker
    return item
