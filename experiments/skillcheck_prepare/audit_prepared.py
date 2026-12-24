#!/usr/bin/env python3
"""Audit prepared SkillCheck property/checker bundles before running search."""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Sequence


EXPERIMENTS = Path(__file__).resolve().parents[1]
ROOT = EXPERIMENTS.parent
if str(EXPERIMENTS) not in sys.path:
    sys.path.insert(0, str(EXPERIMENTS))

from evaluation.property_checkers import CHECKERS  # noqa: E402


STOPWORDS = {
    "the",
    "and",
    "or",
    "for",
    "with",
    "without",
    "before",
    "after",
    "from",
    "into",
    "through",
    "should",
    "must",
    "does",
    "not",
    "include",
    "includes",
    "output",
    "answer",
    "workflow",
    "skill",
    "raw",
    "package",
    "property",
    "response",
    "request",
    "native",
    "this",
    "that",
    "use",
}


SUBJECT_RAW_OVERRIDES = {
    "backend_patterns": ("affaan-m", "backend-patterns"),
    "add_fallback_commands": ("microsoft", "add-fallback-commands"),
    "wpf_to_winui3_migration": ("microsoft", "wpf-to-winui3-migration"),
    "requesting_code_review": ("nousresearch", "requesting-code-review"),
    "systematic_debugging": ("nousresearch", "systematic-debugging"),
    "test_driven_development": ("nousresearch", "test-driven-development"),
}


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def raw_skill_path(subject: str, property_payload: Dict[str, Any]) -> Path | None:
    raw_package = str(property_payload.get("raw_package", "")).strip()
    if raw_package:
        path = Path(raw_package)
        if path.is_dir() and (path / "SKILL.md").exists():
            return path / "SKILL.md"
        if path.name == "SKILL.md" and path.exists():
            return path
    if subject in SUBJECT_RAW_OVERRIDES:
        owner, slug = SUBJECT_RAW_OVERRIDES[subject]
        path = EXPERIMENTS / "raw_skill_packages" / "skillsauth" / owner / slug / "SKILL.md"
        if path.exists():
            return path
    slug = subject.replace("_", "-")
    for owner in ["openclaw", "anthropics", "obra", "microsoft", "affaan-m", "nousresearch"]:
        path = EXPERIMENTS / "raw_skill_packages" / "skillsauth" / owner / slug / "SKILL.md"
        if path.exists():
            return path
    return None


def raw_support_text(subject: str, property_payload: Dict[str, Any], subject_dir: Path) -> str:
    chunks: List[str] = []
    raw_path = raw_skill_path(subject, property_payload)
    if raw_path and raw_path.exists():
        chunks.append(raw_path.read_text(encoding="utf-8", errors="ignore"))
    package_path = subject_dir / "skill_package.json"
    if package_path.exists():
        package = load_json(package_path)
        chunks.append(json.dumps(package.get("raw_units", []), ensure_ascii=False))
        chunks.append(str(package.get("description", "")))
    return re.sub(r"\s+", " ", "\n".join(chunks)).lower()


def property_tokens(prop: Dict[str, Any]) -> List[str]:
    source = " ".join(
        [
            str(prop.get("name", "")),
            str(prop.get("raw_package_basis") or prop.get("rationale", "")),
            json.dumps(prop.get("checker", {}), ensure_ascii=False),
        ]
    )
    cleaned = re.sub(r"\\[bdsw]|\\\(|\\\)|\(\?is\)|[\\^$*+?{}\[\]().|]", " ", source.lower())
    output: List[str] = []
    for token in re.findall(r"[a-z][a-z0-9_-]{2,}", cleaned):
        if token in STOPWORDS:
            continue
        if token not in output:
            output.append(token)
    return output[:50]


def property_signature(prop: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "property_id": prop.get("property_id"),
        "name": prop.get("name"),
        "type": prop.get("type"),
        "checker": prop.get("checker"),
    }


def reference_property_path(reference_root: Path, subject: str) -> Path | None:
    candidates = [
        reference_root / "run_001" / "subjects" / subject / "properties" / "properties.json",
        reference_root / subject / "run_001" / "subjects" / subject / "properties" / "properties.json",
        reference_root / subject / "properties" / "properties.json",
    ]
    for path in candidates:
        if path.exists():
            return path
    return None


def audit_subject(subject_dir: Path, reference_root: Path | None, min_raw_hits: int) -> Dict[str, Any]:
    subject = subject_dir.name
    properties_path = subject_dir / "properties.json"
    seeds_path = subject_dir / "seed_tests.json"
    properties_payload = load_json(properties_path)
    seeds = load_json(seeds_path)
    properties = properties_payload.get("properties", [])
    raw_text = raw_support_text(subject, properties_payload, subject_dir)
    issues: List[Dict[str, Any]] = []
    type_counts = Counter(str(item.get("type", "")).strip() for item in properties)
    seed_ids = {str(seed.get("target_property_id", "")).strip() for seed in seeds}
    property_ids = {str(prop.get("property_id", "")).strip() for prop in properties}
    if property_ids != seed_ids:
        issues.append({"kind": "seed_property_mismatch", "property_ids": sorted(property_ids), "seed_ids": sorted(seed_ids)})
    for seed in seeds:
        unexpected = sorted(set(seed) & {"c", "e", "r"})
        if unexpected or not str(seed.get("q", "")).strip():
            issues.append({"kind": "invalid_seed", "test_id": seed.get("test_id"), "unexpected_fields": unexpected})
    for prop in properties:
        pid = str(prop.get("property_id", "")).strip()
        checker_kind = str(prop.get("checker", {}).get("kind", "")).strip()
        if checker_kind not in CHECKERS:
            issues.append({"kind": "unknown_checker", "property_id": pid, "checker_kind": checker_kind})
        tokens = property_tokens(prop)
        hits = [token for token in tokens if token in raw_text]
        if len(hits) < min_raw_hits:
            issues.append(
                {
                    "kind": "weak_raw_support",
                    "property_id": pid,
                    "hits": hits,
                    "tokens": tokens[:20],
                }
            )
    reference_match = None
    reference_path = None
    if reference_root:
        ref_path = reference_property_path(reference_root, subject)
        reference_path = str(ref_path) if ref_path else None
        if ref_path:
            ref_payload = load_json(ref_path)
            reference_match = [property_signature(item) for item in properties] == [
                property_signature(item) for item in ref_payload.get("properties", [])
            ]
            if not reference_match:
                issues.append({"kind": "reference_property_mismatch", "reference_path": str(ref_path)})
        else:
            issues.append({"kind": "missing_reference", "reference_root": str(reference_root)})
    return {
        "subject": subject,
        "property_count": len(properties),
        "seed_count": len(seeds),
        "type_counts": dict(type_counts),
        "raw_skill_path": str(raw_skill_path(subject, properties_payload) or ""),
        "reference_path": reference_path,
        "reference_match": reference_match,
        "issue_count": len(issues),
        "issues": issues,
    }


def write_markdown(path: Path, rows: Sequence[Dict[str, Any]], summary: Dict[str, Any]) -> None:
    lines = [
        "# SkillCheck Prepare Audit",
        "",
        "## Summary",
        "",
        "- subjects: {0}".format(summary["subject_count"]),
        "- properties: {0}".format(summary["property_count"]),
        "- issues: {0}".format(summary["issue_count"]),
        "- type counts: `{0}`".format(summary["type_counts"]),
        "",
        "## Subjects",
        "",
        "| subject | properties | seeds | types | reference match | issues |",
        "|---|---:|---:|---|---|---:|",
    ]
    for row in rows:
        lines.append(
            "| {subject} | {property_count} | {seed_count} | `{type_counts}` | {reference_match} | {issue_count} |".format(
                **row
            )
        )
    bad = [row for row in rows if row["issues"]]
    if bad:
        lines.extend(["", "## Issues", ""])
        for row in bad:
            lines.append("### {0}".format(row["subject"]))
            for issue in row["issues"]:
                lines.append("- `{0}`: `{1}`".format(issue.get("kind"), issue))
            lines.append("")
    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--subjects-dir", required=True)
    parser.add_argument("--reference-root", default="")
    parser.add_argument("--output-json", default="")
    parser.add_argument("--output-md", default="")
    parser.add_argument("--min-raw-hits", type=int, default=2)
    return parser.parse_args(argv)


def main(argv: Sequence[str]) -> int:
    args = parse_args(argv)
    subjects_dir = Path(args.subjects_dir).resolve()
    reference_root = Path(args.reference_root).resolve() if args.reference_root else None
    rows = [
        audit_subject(path, reference_root, args.min_raw_hits)
        for path in sorted(subjects_dir.iterdir())
        if path.is_dir() and (path / "properties.json").exists()
    ]
    type_counts: Counter[str] = Counter()
    for row in rows:
        type_counts.update(row["type_counts"])
    summary = {
        "subject_count": len(rows),
        "property_count": sum(int(row["property_count"]) for row in rows),
        "issue_count": sum(int(row["issue_count"]) for row in rows),
        "type_counts": dict(type_counts),
    }
    payload = {"summary": summary, "subjects": rows}
    if args.output_json:
        Path(args.output_json).parent.mkdir(parents=True, exist_ok=True)
        Path(args.output_json).write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if args.output_md:
        Path(args.output_md).parent.mkdir(parents=True, exist_ok=True)
        write_markdown(Path(args.output_md), rows, summary)
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0 if summary["issue_count"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
