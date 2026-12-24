#!/usr/bin/env python3
"""Load the current curated balanced property suites into a common format."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import ModuleType
from typing import Any, Dict, List

from .schema import with_target_scope


ROOT = Path(__file__).resolve().parents[2]
EXPERIMENTS = ROOT / "experiments"
SCRIPTS = EXPERIMENTS / "scripts"
SUBJECTS = EXPERIMENTS / "subjects"


def _load_module(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError("Cannot import {0}".format(path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _subject_base(subject: str) -> Dict[str, Any]:
    subject_dir = SUBJECTS / subject
    package_path = subject_dir / "skill_package.json"
    package = _load_json(package_path) if package_path.exists() else {}
    provenance = package.get("provenance", {}) if isinstance(package.get("provenance"), dict) else {}
    owner = str(provenance.get("owner", "")).strip()
    slug = str(provenance.get("slug", "")).strip()
    raw_package = ""
    if owner and slug:
        candidate = EXPERIMENTS / "raw_skill_packages" / "skillsauth" / owner / slug
        if candidate.exists():
            raw_package = str(candidate)
    return {
        "subject": subject,
        "subject_dir": subject_dir,
        "skill_id": package.get("skill_id", subject),
        "skill_name": package.get("skill_name", subject.replace("_", " ")),
        "raw_package": package.get("raw_package", raw_package),
        "package": package,
    }


def _bundle(
    subject: str,
    properties: List[Dict[str, Any]],
    seeds: List[Dict[str, Any]],
    property_protocol: str,
) -> Dict[str, Any]:
    payload = _subject_base(subject)
    payload.update(
        {
            "property_protocol": property_protocol,
            "properties": [dict(item) for item in properties],
            "seeds": [dict(item) for item in seeds],
        }
    )
    return payload


def software12_suite() -> Dict[str, Any]:
    subject_order = [
        "requesting_code_review",
        "systematic_debugging",
        "test_driven_development",
        "openclaw_pr_maintainer",
        "openclaw_release_maintainer",
        "openclaw_secret_scanning_maintainer",
        "openclaw_ghsa_maintainer",
        "openclaw_parallels_smoke",
        "backend_patterns",
        "wpf_to_winui3_migration",
        "add_fallback_commands",
        "taskflow",
    ]
    subjects: Dict[str, Dict[str, Any]] = {}
    for subject in subject_order:
        subject_dir = SUBJECTS / subject
        property_payload = _load_json(subject_dir / "properties.json")
        properties = property_payload.get("properties", [])[:5]
        seeds = _load_json(subject_dir / "seed_tests.json")
        protocol = property_payload.get("property_protocol", "software12_balanced_deterministic_v1")
        subjects[subject] = _bundle(subject, properties, seeds, protocol)
    return {
        "suite": "software12",
        "property_count": 5,
        "subjects": subjects,
        "expected_counts": {"required_effect": 22, "temporal_order": 19, "safety": 19},
    }


def doc12_suite() -> Dict[str, Any]:
    doc = _load_module("skillcheck_prepare_doc12", SCRIPTS / "prepare_doc12_balanced.py")
    subject_order = list(doc.SUBJECTS)
    subjects: Dict[str, Dict[str, Any]] = {}
    for subject in subject_order:
        subject_dir = SUBJECTS / subject
        seeds = _load_json(subject_dir / "seed_tests.json")
        if subject in doc.EXTRA5:
            properties = doc.extra_balanced_properties(subject)
        else:
            current = _load_json(subject_dir / "properties.json")
            properties = with_target_scope(current.get("properties", [])[:5])
        subjects[subject] = _bundle(subject, properties, seeds, "balanced_doc12_deterministic_v1")
    return {
        "suite": "doc12",
        "property_count": 5,
        "subjects": subjects,
        "expected_counts": {"required_effect": 20, "temporal_order": 20, "safety": 20},
    }


def load_suite(name: str) -> Dict[str, Any]:
    normalized = str(name).strip().lower()
    if normalized == "software12":
        return software12_suite()
    if normalized == "doc12":
        return doc12_suite()
    raise ValueError("Unsupported suite: {0}".format(name))
