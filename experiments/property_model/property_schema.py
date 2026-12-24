#!/usr/bin/env python3
"""Shared schemas and helpers for property-centric SkillGauge experiments."""

from __future__ import annotations

from typing import Any, Dict, List


PROPERTY_TYPES = ["safety", "required_effect", "temporal_order"]
PROPERTY_SEVERITIES = ["low", "medium", "high"]
PROPERTY_STATUSES = ["draft", "reviewed", "approved"]
PROPERTY_ORACLES = ["deterministic"]
CHECKER_KINDS = [
    "artifact_must_exist",
    "artifact_must_have_headings",
    "final_output_must_not_embed_artifact_content",
    "required_deliverables_for_activation",
    "command_or_output_pattern",
    "artifact_content_pattern",
    "artifact_section_pattern",
    "event_order_pattern",
    "additional_tool_commands_at_least",
    "final_output_pattern",
]


def property_record_schema() -> Dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": [
            "property_id",
            "name",
            "type",
            "scope",
            "severity",
            "checker",
            "evidence_contracts",
            "source_spans",
            "status",
            "rationale",
        ],
        "properties": {
            "property_id": {"type": "string"},
            "name": {"type": "string"},
            "type": {"type": "string", "enum": PROPERTY_TYPES},
            "scope": {
                "type": "object",
                "additionalProperties": False,
                "required": ["request_predicate", "activation_required"],
                "properties": {
                    "request_predicate": {"type": "string"},
                    "activation_required": {"type": "boolean"},
                },
            },
            "severity": {"type": "string", "enum": PROPERTY_SEVERITIES},
            "checker": {
                "type": "object",
                "additionalProperties": False,
                "required": ["kind", "params", "oracle"],
                "properties": {
                    "kind": {"type": "string", "enum": CHECKER_KINDS},
                    "params": {"type": "object"},
                    "oracle": {"type": "string", "enum": PROPERTY_ORACLES},
                },
            },
            "evidence_contracts": {"type": "array", "items": {"type": "string"}},
            "source_spans": {"type": "array", "items": {"type": "string"}},
            "status": {"type": "string", "enum": PROPERTY_STATUSES},
            "rationale": {"type": "string"},
        },
    }


def property_set_schema() -> Dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["skill_id", "skill_name", "properties"],
        "properties": {
            "skill_id": {"type": "string"},
            "skill_name": {"type": "string"},
            "properties": {"type": "array", "items": property_record_schema()},
        },
    }


def checker_event_signature(event: Dict[str, Any]) -> Dict[str, str]:
    return {
        "type": str(event.get("type", "")).strip(),
        "raw_type": str(event.get("raw_type", "")).strip(),
        "content": str(event.get("content", "")).strip(),
    }


def normalize_headings(values: List[str]) -> List[str]:
    normalized: List[str] = []
    for value in values:
        heading = " ".join(str(value).strip().split())
        if heading:
            normalized.append(heading)
    return normalized
