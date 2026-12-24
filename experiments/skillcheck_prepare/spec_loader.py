#!/usr/bin/env python3
"""Load an explicit new-skill preparation spec."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict

from .templates import property_from_spec


def load_spec(path: Path) -> Dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    subject = str(payload.get("subject") or payload.get("skill_id") or "").strip()
    if not subject:
        raise ValueError("Spec must include subject or skill_id")
    if payload.get("properties"):
        properties = payload.get("properties", [])
    else:
        properties = [property_from_spec(item) for item in payload.get("property_specs", [])]
    seeds = payload.get("seeds", payload.get("seed_tests", []))
    return {
        "suite": str(payload.get("suite", "custom")),
        "property_count": int(payload.get("property_count", len(properties) or 5)),
        "subjects": {
            subject: {
                "subject": subject,
                "subject_dir": Path(payload.get("subject_dir", "")) if payload.get("subject_dir") else Path(),
                "skill_id": payload.get("skill_id", subject),
                "skill_name": payload.get("skill_name", subject.replace("_", " ")),
                "raw_package": payload.get("raw_package", ""),
                "property_protocol": payload.get("property_protocol", "skillcheck_prepare_custom_v1"),
                "properties": properties,
                "seeds": seeds,
                "package": payload.get("skill_package", {}),
            }
        },
        "expected_counts": payload.get("expected_counts"),
    }
