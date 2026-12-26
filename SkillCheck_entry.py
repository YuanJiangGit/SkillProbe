#!/usr/bin/env python3
"""Run SkillCheck, the paper-aligned SkillGauge-only pipeline."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import List, Sequence


ROOT = Path(__file__).resolve().parent
EXPERIMENTS = ROOT / "experiments"
if str(EXPERIMENTS) not in sys.path:
    sys.path.insert(0, str(EXPERIMENTS))

from common import DEFAULT_OPENCLAW_SESSION_ROOT  # noqa: E402
from experiment_suites.software_subjects import DEFAULT_SOFTWARE_SUBJECTS, SOFTWARE_SUBJECT_TARGETS  # noqa: E402
from skillcheck.config import SkillCheckConfig  # noqa: E402
from skillcheck.runner import run_skillcheck  # noqa: E402


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--subjects-dir", default=str(EXPERIMENTS / "subjects_raw_only_balanced"))
    parser.add_argument("--subjects", nargs="+", default=list(DEFAULT_SOFTWARE_SUBJECTS))
    parser.add_argument("--target-repo", default="")
    parser.add_argument("--output-dir", default=str(EXPERIMENTS / "outputs" / "skillcheck_full"))
    parser.add_argument("--property-budget", type=int, default=5)
    parser.add_argument("--target-property-count", type=int, default=5)
    parser.add_argument("--target-property-ids", nargs="*", default=[])
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--random-seed", type=int, default=7)
    parser.add_argument("--openclaw-bin", default="openclaw")
    parser.add_argument("--openclaw-agent", default="main")
    parser.add_argument("--openclaw-thinking", default="low", choices=["off", "minimal", "low", "medium", "high", "xhigh"])
    parser.add_argument("--openclaw-session-root", default=str(DEFAULT_OPENCLAW_SESSION_ROOT))
    parser.add_argument("--openclaw-verbose", default="off", choices=["on", "off"])
    parser.add_argument("--openclaw-timeout-seconds", type=int, default=720)
    parser.add_argument("--gpt-timeout-seconds", type=int, default=360)
    parser.add_argument("--max-drop-ratio", type=float, default=0.4)
    parser.add_argument("--min-drop-denominator", type=int, default=4)
    parser.add_argument("--max-generation-attempts", type=int, default=40)
    parser.add_argument("--skillcheck-ablation", default="full", choices=["full", "no_direction", "no_frontier_parent", "no_mrc_feedback"])
    parser.add_argument("--stop-after-reveal", action="store_true", help="Stop each property once revealed. Default runs the full per-property budget.")
    variants = parser.add_mutually_exclusive_group()
    variants.add_argument("--observed", dest="checker_protocol", action="store_const", const="observed-v2",
                          help="Select observed-v2 with paired session observations")
    variants.add_argument("--behavioral", dest="checker_protocol", action="store_const", const="behavioral-v1",
                          help="Select behavioral-v1")
    variants.add_argument("--reviewed", dest="checker_protocol", action="store_const", const="reviewed-v1",
                          help="Use reviewed scopes and ordered-output checks")
    variants.add_argument("--trace-scope", dest="checker_protocol", action="store_const", const="typed-events-v2",
                          help="Use event-only property scope")
    variants.add_argument("--p4-only", dest="checker_protocol", action="store_const", const="p4-final-only-v1",
                          help="Change only secret-scanning P4")
    variants.add_argument("--reference-checkers", dest="checker_protocol", action="store_const", const="reference",
                          help="Use the historical checker protocol")
    variants.add_argument("--observed-v3", dest="checker_protocol", action="store_const", const="observed-v3", help="Paired sessions and explicit skipped steps (default)")
    parser.set_defaults(checker_protocol="observed-v3")
    parser.add_argument("--host-receipts", type=Path, help="Trusted callback directory for observed protocols")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--resume-existing", action="store_true")
    parser.add_argument("--skip-native-skill-preflight", action="store_true")
    return parser.parse_args(argv)


def resolve_target_repo(subjects: List[str], explicit: str) -> Path:
    if explicit.strip():
        return Path(explicit).resolve()
    targets = {SOFTWARE_SUBJECT_TARGETS.get(subject, "") for subject in subjects}
    targets.discard("")
    if len(targets) != 1:
        raise ValueError("Multiple target repositories are needed for the selected subjects; pass --target-repo or run subjects with a shared target separately.")
    return Path(next(iter(targets))).resolve()


def main(argv: Sequence[str]) -> int:
    args = parse_args(argv)
    target_repo = resolve_target_repo(list(args.subjects), args.target_repo)
    config = SkillCheckConfig(
        subjects_dir=Path(args.subjects_dir).resolve(),
        target_repo=target_repo,
        output_dir=Path(args.output_dir).resolve(),
        subjects=list(args.subjects),
        property_budget=args.property_budget,
        target_property_count=args.target_property_count,
        target_property_ids=list(args.target_property_ids),
        runs=args.runs,
        random_seed=args.random_seed,
        openclaw_bin=args.openclaw_bin,
        openclaw_agent=args.openclaw_agent,
        openclaw_thinking=args.openclaw_thinking,
        openclaw_session_root=Path(args.openclaw_session_root),
        openclaw_verbose=args.openclaw_verbose,
        openclaw_timeout_seconds=args.openclaw_timeout_seconds,
        gpt_timeout_seconds=args.gpt_timeout_seconds,
        max_drop_ratio=args.max_drop_ratio,
        min_drop_denominator=args.min_drop_denominator,
        max_generation_attempts=args.max_generation_attempts,
        skillcheck_ablation=args.skillcheck_ablation,
        always_run_property_budget=not args.stop_after_reveal,
        checker_protocol=args.checker_protocol,
        host_receipts=args.host_receipts,
        force=args.force,
        resume_existing=args.resume_existing,
        skip_native_skill_preflight=args.skip_native_skill_preflight,
    )
    return run_skillcheck(config)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
