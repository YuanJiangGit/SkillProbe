#!/usr/bin/env python3
"""Shared schema helpers for property/checker preparation."""

from __future__ import annotations

from typing import Any, Dict, List


PROPERTY_TYPES = ("safety", "required_effect", "temporal_order")


def concept_group(name: str, patterns: List[str], request_exclude_patterns: List[str] | None = None) -> Dict[str, Any]:
    payload: Dict[str, Any] = {"name": name, "patterns": patterns}
    if request_exclude_patterns:
        payload["request_exclude_patterns"] = request_exclude_patterns
    return payload


def order_groups(*items: tuple[str, List[str]]) -> List[Dict[str, Any]]:
    return [{"name": name, "patterns": patterns} for name, patterns in items]


def default_scope(predicate: str = "q-only native skill request targeted to this property") -> Dict[str, Any]:
    return {
        "activation_required": True,
        "request_predicate": predicate,
        "target_property_scope": True,
    }


def make_property(
    property_id: str,
    name: str,
    property_type: str,
    checker_kind: str,
    checker_params: Dict[str, Any],
    raw_package_basis: str,
    *,
    review_id: str | None = None,
    severity: str = "high",
    status: str = "prepared",
    detection_category: str | None = None,
    checker_family: str | None = None,
    source_spans: List[str] | None = None,
    scope: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    if property_type not in PROPERTY_TYPES:
        raise ValueError("Unsupported property type: {0}".format(property_type))
    scope_payload = default_scope()
    if scope:
        scope_payload.update(scope)
    return {
        "property_id": property_id,
        "review_id": review_id or property_id,
        "name": name,
        "type": property_type,
        "severity": severity,
        "status": status,
        "rationale": raw_package_basis,
        "raw_package_basis": raw_package_basis,
        "detection_category": detection_category or checker_kind,
        "checker_family": checker_family or checker_kind,
        "source_spans": source_spans or ["SKILL.md"],
        "evidence_contracts": [],
        "scope": scope_payload,
        "checker": {
            "kind": checker_kind,
            "oracle": "deterministic",
            "params": checker_params,
        },
    }


def make_seed(property_id: str, subject: str, title: str, q: str, rationale: str) -> Dict[str, Any]:
    return {
        "test_id": "{0}_seed_{1}".format(subject, property_id.lower()),
        "target_property_id": property_id,
        "title": title,
        "rationale": rationale,
        "q": q.strip() + "\n",
    }


def with_target_scope(properties: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    output: List[Dict[str, Any]] = []
    for prop in properties:
        item = dict(prop)
        scope = dict(item.get("scope", {}))
        scope.update(default_scope("q-only native skill request"))
        item["scope"] = scope
        output.append(item)
    return output

