#!/usr/bin/env python3
"""Prepare raw-package-grounded SkillCheck property/checker bundles."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence


EXPERIMENTS = Path(__file__).resolve().parents[1]
ROOT = EXPERIMENTS.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(EXPERIMENTS) not in sys.path:
    sys.path.insert(0, str(EXPERIMENTS))

from common import GPTJsonRunner  # noqa: E402
from skillcheck_prepare.raw_builder import (  # noqa: E402
    build_subject_from_raw_skill,
    build_suite_from_raw_manifest,
    expected_counts_for_subjects,
    parse_counts_json,
)
from skillcheck_prepare.spec_loader import load_spec  # noqa: E402
from skillcheck_prepare.writer import write_suite  # noqa: E402


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-skill-package", help="Raw skill package directory, or a SKILL.md inside it.")
    parser.add_argument("--raw-suite-manifest", help="JSON manifest listing raw skill packages to prepare.")
    parser.add_argument("--subject", default="", help="Subject id override for --raw-skill-package.")
    parser.add_argument("--skill-id", default="", help="Skill id override for --raw-skill-package.")
    parser.add_argument("--skill-name", default="", help="Skill name override for --raw-skill-package.")
    parser.add_argument("--spec", help="Explicit user-authored preparation spec. This mode does not read legacy suites.")
    parser.add_argument("--subjects", nargs="*", default=None, help="Optional subset of prepared subjects to write.")
    parser.add_argument("--output-subjects-dir", default=str(EXPERIMENTS / "subjects"))
    parser.add_argument("--property-count", type=int, default=5)
    parser.add_argument(
        "--per-skill-counts-json",
        default="",
        help='Per-skill type counts, e.g. {"required_effect":2,"temporal_order":2,"safety":1}.',
    )
    parser.add_argument("--gpt-timeout-seconds", type=int, default=360)
    parser.add_argument("--generation-log-dir", default="", help="Optional directory for raw GPT generation logs.")
    parser.add_argument("--force", action="store_true", help="Overwrite current properties/seed files after backup.")
    parser.add_argument("--skip-balance-check", action="store_true")
    return parser.parse_args(argv)


def main(argv: Sequence[str]) -> int:
    args = parse_args(argv)
    modes = [bool(args.raw_skill_package), bool(args.raw_suite_manifest), bool(args.spec)]
    if sum(1 for item in modes if item) != 1:
        raise SystemExit("Pass exactly one of --raw-skill-package, --raw-suite-manifest, or --spec")
    counts = parse_counts_json(args.per_skill_counts_json, args.property_count)
    if args.spec:
        suite = load_spec(Path(args.spec).resolve())
    else:
        runner = GPTJsonRunner(timeout_seconds=int(args.gpt_timeout_seconds))
        log_dir = Path(args.generation_log_dir).resolve() if args.generation_log_dir else None
        if args.raw_skill_package:
            subject_payload = build_subject_from_raw_skill(
                Path(args.raw_skill_package).resolve(),
                runner=runner,
                subject=args.subject,
                skill_id=args.skill_id,
                skill_name=args.skill_name,
                property_count=args.property_count,
                per_skill_counts=counts,
                log_dir=log_dir,
            )
            suite = {
                "suite": subject_payload["subject"],
                "property_count": args.property_count,
                "subjects": {subject_payload["subject"]: subject_payload},
                "expected_counts": expected_counts_for_subjects(1, counts),
            }
        else:
            suite = build_suite_from_raw_manifest(
                Path(args.raw_suite_manifest).resolve(),
                runner=runner,
                property_count=args.property_count,
                per_skill_counts=counts,
                log_dir=log_dir,
            )
    summary = write_suite(
        suite,
        Path(args.output_subjects_dir).resolve(),
        force=args.force,
        subjects=args.subjects,
        skip_balance_check=args.skip_balance_check,
    )
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

