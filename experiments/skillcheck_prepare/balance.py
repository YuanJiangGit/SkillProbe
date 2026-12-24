#!/usr/bin/env python3
"""Balance and validation utilities for prepared property sets."""

from __future__ import annotations

from collections import Counter
from typing import Any, Dict, Iterable, List, Sequence

from .schema import PROPERTY_TYPES


def count_property_types(properties: Iterable[Dict[str, Any]]) -> Dict[str, int]:
    counts: Counter[str] = Counter()
    for item in properties:
        counts[str(item.get("type", "")).strip()] += 1
    return {key: counts.get(key, 0) for key in PROPERTY_TYPES}


def balanced_targets(total: int) -> Dict[str, int]:
    base = total // len(PROPERTY_TYPES)
    remainder = total % len(PROPERTY_TYPES)
    counts = {key: base for key in PROPERTY_TYPES}
    for key in PROPERTY_TYPES[:remainder]:
        counts[key] += 1
    return counts


def validate_prepared_subject(
    subject: str,
    properties: Sequence[Dict[str, Any]],
    seeds: Sequence[Dict[str, Any]],
    *,
    property_count: int = 5,
) -> None:
    if len(properties) != property_count:
        raise ValueError("{0} has {1} properties; expected {2}".format(subject, len(properties), property_count))
    if len(seeds) != property_count:
        raise ValueError("{0} has {1} seeds; expected {2}".format(subject, len(seeds), property_count))
    property_ids = {str(item.get("property_id", "")).strip() for item in properties}
    seed_ids = {str(item.get("target_property_id", "")).strip() for item in seeds}
    if property_ids != seed_ids:
        raise ValueError("{0} property ids do not match seed target ids".format(subject))
    for item in properties:
        property_type = str(item.get("type", "")).strip()
        if property_type not in PROPERTY_TYPES:
            raise ValueError("{0}/{1} has unsupported type {2}".format(subject, item.get("property_id"), property_type))
        checker = item.get("checker", {})
        if not isinstance(checker, dict) or not str(checker.get("kind", "")).strip():
            raise ValueError("{0}/{1} is missing checker.kind".format(subject, item.get("property_id")))
        if checker.get("oracle") != "deterministic":
            raise ValueError("{0}/{1} checker oracle must be deterministic".format(subject, item.get("property_id")))
    for seed in seeds:
        q = str(seed.get("q", "")).strip()
        if not q:
            raise ValueError("{0}/{1} seed must be q-only and include non-empty q".format(subject, seed.get("test_id")))
        unexpected = sorted(set(seed) & {"c", "e", "r"})
        if unexpected:
            raise ValueError("{0}/{1} seed contains non-q fields: {2}".format(subject, seed.get("test_id"), unexpected))


def validate_suite_balance(
    suite_name: str,
    subjects: Dict[str, Dict[str, Any]],
    *,
    expected_counts: Dict[str, int] | None = None,
    property_count: int = 5,
) -> Dict[str, int]:
    all_properties: List[Dict[str, Any]] = []
    for subject, payload in subjects.items():
        validate_prepared_subject(
            subject,
            payload.get("properties", []),
            payload.get("seeds", []),
            property_count=property_count,
        )
        all_properties.extend(payload.get("properties", []))
    counts = count_property_types(all_properties)
    expected = expected_counts or balanced_targets(len(all_properties))
    if counts != expected:
        raise ValueError("{0} property type counts {1} do not match expected {2}".format(suite_name, counts, expected))
    return counts

