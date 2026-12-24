"""Shared runners for RQ1/RQ2 software-skill experiment suites."""

from __future__ import annotations

import json
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Sequence

from .software_subjects import DEFAULT_SOFTWARE_SUBJECTS, SOFTWARE_SUBJECT_TARGETS


ROOT = Path(__file__).resolve().parents[2]
EXPERIMENTS = ROOT / "experiments"
ABLATIONS = ["audit_guided_mutation", "no_frontier_parent", "no_mrc_feedback"]
SKILLGAUGE_ABLATION_CHOICES = [
    "full",
    "audit_guidance",
    "audit_guided_mutation",
    "no_audit_guidance",
    "no_frontier_parent",
    "no_mrc_feedback",
    "no_reflection_direction",
]


@dataclass
class SoftwareRunConfig:
    output_root: Path
    subjects: List[str] = field(default_factory=lambda: list(DEFAULT_SOFTWARE_SUBJECTS))
    methods: List[str] = field(default_factory=lambda: ["skillgauge"])
    property_budget: int = 5
    target_property_count: int = 5
    openclaw_thinking: str = "low"
    openclaw_timeout_seconds: int = 720
    gpt_timeout_seconds: int = 360
    max_drop_ratio: float = 0.4
    max_generation_attempts: int = 40
    paraphrase_clean_seed_source_dir: str = ""
    paraphrase_allow_failure_seeds: bool = False
    require_clean_seeds: bool = False
    clean_seed_attempts: int = 3
    clean_seed_source_dir: str = ""
    clean_seed_source_only: bool = False
    allow_dirty_seed_when_clean_missing: bool = False
    skillgauge_ablation: str = "full"
    force: bool = False
    resume_existing: bool = False


@dataclass
class AblationRunConfig:
    output_root: Path
    ablations: List[str] = field(default_factory=lambda: list(ABLATIONS))
    subjects: List[str] = field(default_factory=list)
    property_budget: int = 5
    target_property_count: int = 5
    openclaw_timeout_seconds: int = 720
    gpt_timeout_seconds: int = 360
    max_drop_ratio: float = 0.4
    max_generation_attempts: int = 40
    require_clean_seeds: bool = False
    clean_seed_attempts: int = 3
    clean_seed_source_dir: str = ""
    clean_seed_source_only: bool = False
    allow_dirty_seed_when_clean_missing: bool = False
    force: bool = False
    resume_existing: bool = False


def write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _validate_subjects(subjects: Sequence[str]) -> None:
    unknown = [subject for subject in subjects if subject not in SOFTWARE_SUBJECT_TARGETS]
    if unknown:
        raise ValueError("Unknown subjects: " + ", ".join(unknown))


def run_software_subject(config: SoftwareRunConfig, subject: str) -> Dict[str, object]:
    _validate_subjects([subject])
    target_repo = SOFTWARE_SUBJECT_TARGETS[subject]
    subject_output = config.output_root / subject
    logs_dir = config.output_root / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    cmd: List[str] = [
        sys.executable,
        "experiments/scripts/run_rq1.py",
        "--subjects",
        subject,
        "--target-repo",
        target_repo,
        "--output-dir",
        str(subject_output),
        "--methods",
        *config.methods,
        "--target-property-count",
        str(config.target_property_count),
        "--property-budget",
        str(config.property_budget),
        "--runs",
        "1",
        "--openclaw-thinking",
        config.openclaw_thinking,
        "--openclaw-timeout-seconds",
        str(config.openclaw_timeout_seconds),
        "--gpt-timeout-seconds",
        str(config.gpt_timeout_seconds),
        "--max-drop-ratio",
        str(config.max_drop_ratio),
        "--max-generation-attempts",
        str(config.max_generation_attempts),
        "--always-run-property-budget",
        "--skillgauge-ablation",
        config.skillgauge_ablation,
    ]
    if config.paraphrase_clean_seed_source_dir:
        cmd.extend(["--paraphrase-clean-seed-source-dir", config.paraphrase_clean_seed_source_dir])
    if config.paraphrase_allow_failure_seeds:
        cmd.append("--paraphrase-allow-failure-seeds")
    if config.require_clean_seeds:
        cmd.append("--require-clean-seeds")
        cmd.extend(["--clean-seed-attempts", str(config.clean_seed_attempts)])
    if config.clean_seed_source_dir:
        cmd.extend(["--clean-seed-source-dir", config.clean_seed_source_dir])
    if config.clean_seed_source_only:
        cmd.append("--clean-seed-source-only")
    if config.allow_dirty_seed_when_clean_missing:
        cmd.append("--allow-dirty-seed-when-clean-missing")
    if config.force:
        cmd.append("--force")
    if config.resume_existing:
        cmd.append("--resume-existing")
    stdout_path = logs_dir / f"{subject}.stdout.log"
    stderr_path = logs_dir / f"{subject}.stderr.log"
    started = time.time()
    with stdout_path.open("w", encoding="utf-8") as stdout, stderr_path.open("w", encoding="utf-8") as stderr:
        proc = subprocess.run(cmd, cwd=ROOT, stdout=stdout, stderr=stderr, text=True)
    return {
        "subject": subject,
        "target_repo": target_repo,
        "output_dir": str(subject_output),
        "stdout_log": str(stdout_path),
        "stderr_log": str(stderr_path),
        "returncode": proc.returncode,
        "elapsed_seconds": round(time.time() - started, 3),
        "status": "completed" if proc.returncode == 0 else "failed",
    }


def run_software_suite(config: SoftwareRunConfig) -> int:
    _validate_subjects(config.subjects)
    config.output_root.mkdir(parents=True, exist_ok=True)
    progress_path = config.output_root / "progress.json"
    summaries: List[Dict[str, object]] = []
    for subject in config.subjects:
        summary = run_software_subject(config, subject)
        summaries.append(summary)
        write_json(
            progress_path,
            {
                "status": "running" if summary["returncode"] == 0 and subject != config.subjects[-1] else "stopped",
                "completed_subjects": [item["subject"] for item in summaries if item["returncode"] == 0],
                "summaries": summaries,
            },
        )
        if summary["returncode"] != 0:
            print(json.dumps({"status": "failed", "failed_subject": subject, "summaries": summaries}, indent=2, sort_keys=True))
            return int(summary["returncode"])
    write_json(progress_path, {"status": "completed", "completed_subjects": config.subjects, "summaries": summaries})
    print(json.dumps({"status": "completed", "summaries": summaries}, indent=2, sort_keys=True))
    return 0


def run_ablation_variant(config: AblationRunConfig, ablation: str) -> Dict[str, object]:
    if ablation not in SKILLGAUGE_ABLATION_CHOICES:
        raise ValueError("Unknown ablation: " + ablation)
    ablation_out = config.output_root / ablation
    suite_config = SoftwareRunConfig(
        output_root=ablation_out,
        subjects=list(config.subjects or DEFAULT_SOFTWARE_SUBJECTS),
        methods=["skillgauge"],
        property_budget=config.property_budget,
        target_property_count=config.target_property_count,
        openclaw_thinking=config.openclaw_thinking,
        openclaw_timeout_seconds=config.openclaw_timeout_seconds,
        gpt_timeout_seconds=config.gpt_timeout_seconds,
        max_drop_ratio=config.max_drop_ratio,
        max_generation_attempts=config.max_generation_attempts,
        require_clean_seeds=config.require_clean_seeds,
        clean_seed_attempts=config.clean_seed_attempts,
        clean_seed_source_dir=config.clean_seed_source_dir,
        clean_seed_source_only=config.clean_seed_source_only,
        allow_dirty_seed_when_clean_missing=config.allow_dirty_seed_when_clean_missing,
        skillgauge_ablation=ablation,
        force=config.force,
        resume_existing=config.resume_existing,
    )
    returncode = run_software_suite(suite_config)
    return {
        "ablation": ablation,
        "output_dir": str(ablation_out),
        "returncode": returncode,
        "status": "completed" if returncode == 0 else "failed",
    }


def run_ablation_suite(config: AblationRunConfig) -> int:
    unknown = [item for item in config.ablations if item not in SKILLGAUGE_ABLATION_CHOICES]
    if unknown:
        raise ValueError("Unknown ablations: " + ", ".join(unknown))
    config.output_root.mkdir(parents=True, exist_ok=True)
    summaries: List[Dict[str, object]] = []
    progress_path = config.output_root / "progress.json"
    for ablation in config.ablations:
        summary = run_ablation_variant(config, ablation)
        summaries.append(summary)
        write_json(progress_path, {"status": "running", "summaries": summaries})
        if summary["returncode"] != 0:
            write_json(progress_path, {"status": "failed", "summaries": summaries})
            print(json.dumps({"status": "failed", "failed_ablation": ablation, "summaries": summaries}, indent=2, sort_keys=True))
            return int(summary["returncode"])
    write_json(progress_path, {"status": "completed", "summaries": summaries})
    print(json.dumps({"status": "completed", "summaries": summaries}, indent=2, sort_keys=True))
    return 0
