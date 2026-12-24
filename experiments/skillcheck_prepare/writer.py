#!/usr/bin/env python3
"""Write prepared property/checker bundles into SkillCheck subject folders."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any, Dict, Iterable, Sequence

from .balance import validate_suite_balance


def dump_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=True) + "\n", encoding="utf-8")


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _copy_if_exists(source: Path, target: Path) -> None:
    if source.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)


def _backup_existing(path: Path, suffix: str) -> None:
    if path.exists():
        backup = path.with_name(path.name + suffix)
        if not backup.exists():
            shutil.copy2(path, backup)


def write_subject_bundle(subject: str, payload: Dict[str, Any], output_subjects_dir: Path, *, force: bool) -> Dict[str, Any]:
    target_dir = output_subjects_dir / subject
    source_dir = Path(payload.get("subject_dir", ""))
    target_dir.mkdir(parents=True, exist_ok=True)
    if source_dir.exists() and source_dir.resolve() != target_dir.resolve():
        for filename in ["skill_package.json", "contracts.json", "README.md"]:
            _copy_if_exists(source_dir / filename, target_dir / filename)
    for filename in ["properties.json", "seed_tests.json"]:
        path = target_dir / filename
        if path.exists() and not force:
            _backup_existing(path, ".old_before_skillcheck_prepare")
    package = payload.get("package") if isinstance(payload.get("package"), dict) else {}
    if package and not (target_dir / "skill_package.json").exists():
        dump_json(target_dir / "skill_package.json", package)
    if not (target_dir / "contracts.json").exists():
        dump_json(
            target_dir / "contracts.json",
            {
                "skill_id": payload.get("skill_id", subject),
                "skill_name": payload.get("skill_name", subject.replace("_", " ")),
                "description": payload.get("package", {}).get("description", payload.get("skill_name", subject.replace("_", " "))),
                "contracts": [],
                "contract_sets": {"T": [], "C": [], "R": [], "F": []},
                "construction": {
                    "protocol": "skillcheck_prepare_property_only_v1",
                    "note": "Counterexample generation uses the prepared property/checker bundle.",
                },
            },
        )
    dump_json(
        target_dir / "properties.json",
        {
            "skill_id": payload.get("skill_id", subject),
            "skill_name": payload.get("skill_name", subject.replace("_", " ")),
            "property_protocol": payload.get("property_protocol", "skillcheck_prepare_balanced_v1"),
            "raw_package": payload.get("raw_package", ""),
            "properties": payload.get("properties", []),
        },
    )
    dump_json(target_dir / "seed_tests.json", payload.get("seeds", []))
    return {
        "subject": subject,
        "subject_dir": str(target_dir),
        "properties": str(target_dir / "properties.json"),
        "seed_tests": str(target_dir / "seed_tests.json"),
    }


def write_suite(
    suite: Dict[str, Any],
    output_subjects_dir: Path,
    *,
    force: bool = False,
    subjects: Sequence[str] | None = None,
    skip_balance_check: bool = False,
) -> Dict[str, Any]:
    all_subjects: Dict[str, Dict[str, Any]] = suite["subjects"]
    selected_names = [str(item).strip() for item in (subjects or all_subjects.keys()) if str(item).strip()]
    selected = {name: all_subjects[name] for name in selected_names}
    expected_counts = suite.get("expected_counts") if not subjects else None
    property_count = int(suite.get("property_count", 5))
    counts = (
        validate_suite_balance(
            suite.get("suite", "prepared"),
            selected,
            expected_counts=expected_counts,
            property_count=property_count,
        )
        if not skip_balance_check
        else {}
    )
    rows = [write_subject_bundle(subject, payload, output_subjects_dir, force=force) for subject, payload in selected.items()]
    summary = {
        "suite": suite.get("suite", "prepared"),
        "output_subjects_dir": str(output_subjects_dir),
        "subject_count": len(rows),
        "property_count_per_subject": property_count,
        "property_type_counts": counts,
        "subjects": rows,
    }
    dump_json(output_subjects_dir / "skillcheck_prepare_manifest.json", summary)
    return summary
