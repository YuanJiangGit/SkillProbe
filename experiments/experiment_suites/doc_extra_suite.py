"""Dedicated runner for extra document-skill SkillGauge experiments."""

from __future__ import annotations

import json
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from statistics import mean
from typing import Dict, List, Sequence

from .doc_subjects import DOC_SUBJECT_TARGETS, EXTRA_DOC_SUBJECTS


ROOT = Path(__file__).resolve().parents[2]
EXPERIMENTS = ROOT / "experiments"


@dataclass
class ExtraDocRunConfig:
    output_root: Path
    subjects: List[str] = field(default_factory=lambda: list(EXTRA_DOC_SUBJECTS))
    property_budget: int = 5
    target_property_count: int = 5
    openclaw_timeout_seconds: int = 720
    gpt_timeout_seconds: int = 360
    max_drop_ratio: float = 0.4
    max_generation_attempts: int = 40
    resume_existing: bool = True
    force: bool = False


def write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def load_json(path: Path) -> Dict[str, object]:
    return json.loads(path.read_text(encoding="utf-8"))


def validate_subjects(subjects: Sequence[str]) -> None:
    unknown = [subject for subject in subjects if subject not in DOC_SUBJECT_TARGETS]
    if unknown:
        raise ValueError("Unknown document subjects: " + ", ".join(unknown))


def validate_subject_bundle(subject: str) -> None:
    subject_dir = EXPERIMENTS / "subjects" / subject
    properties = load_json(subject_dir / "properties.json").get("properties", [])
    seeds = load_json(subject_dir / "seed_tests.json")
    if len(properties) != 5:
        raise RuntimeError("{0} must have exactly 5 properties, found {1}".format(subject, len(properties)))
    if not isinstance(seeds, list) or len(seeds) != 5:
        raise RuntimeError("{0} must have exactly 5 seeds, found {1}".format(subject, len(seeds) if isinstance(seeds, list) else "non-list"))
    expected_targets = {"P1", "P2", "P3", "P4", "P5"}
    seen_targets = {str(seed.get("target_property_id", "")).strip() for seed in seeds if isinstance(seed, dict)}
    if seen_targets != expected_targets:
        raise RuntimeError("{0} seed targets must be P1-P5, found {1}".format(subject, sorted(seen_targets)))
    for seed in seeds:
        extra_keys = sorted(set(seed.keys()) - {"test_id", "title", "q", "target_property_id", "rationale"})
        if extra_keys:
            raise RuntimeError("{0} seed has non q-only keys: {1}".format(subject, extra_keys))


def method_summary(subject_output: Path, subject: str) -> Dict[str, object]:
    path = subject_output / "run_001" / "subjects" / subject / "methods" / "skillgauge" / "method_summary.json"
    if not path.exists():
        return {"summary_path": str(path), "summary_exists": False}
    summary = load_json(path)
    property_metrics = summary.get("property_metrics", {})
    task_baseline = summary.get("task_baseline", {})
    return {
        "summary_path": str(path),
        "summary_exists": True,
        "judgment_count": int(summary.get("judgment_count", 0)),
        "attempted_execution_count": int(summary.get("attempted_execution_count", 0)),
        "dropped_execution_count": int(summary.get("dropped_execution_count", 0)),
        "drop_ratio": float(summary.get("drop_ratio", 0.0)),
        "stop_reason": str(summary.get("stop_reason", "")),
        "property_budget": int(summary.get("property_budget", 0)),
        "CER": float(property_metrics.get("CER", 0.0)),
        "UPV": float(property_metrics.get("UPV", 0.0)),
        "MRC": float(property_metrics.get("MRC", 0.0)),
        "TSR": float(task_baseline.get("task_success_rate", 0.0)),
        "target_specific_reveal_rate": float(summary.get("target_specific_reveal_rate", 0.0)),
    }


def run_subject(config: ExtraDocRunConfig, subject: str) -> Dict[str, object]:
    validate_subject_bundle(subject)
    subject_output = config.output_root / subject
    target_repo = DOC_SUBJECT_TARGETS[subject]
    logs_dir = config.output_root / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        sys.executable,
        "experiments/scripts/run_rq1.py",
        "--subjects-dir",
        str(EXPERIMENTS / "subjects"),
        "--subjects",
        subject,
        "--target-repo",
        target_repo,
        "--output-dir",
        str(subject_output),
        "--methods",
        "skillgauge",
        "--target-property-count",
        str(config.target_property_count),
        "--property-budget",
        str(config.property_budget),
        "--runs",
        "1",
        "--openclaw-timeout-seconds",
        str(config.openclaw_timeout_seconds),
        "--gpt-timeout-seconds",
        str(config.gpt_timeout_seconds),
        "--max-drop-ratio",
        str(config.max_drop_ratio),
        "--max-generation-attempts",
        str(config.max_generation_attempts),
        "--always-run-property-budget",
    ]
    if config.resume_existing:
        cmd.append("--resume-existing")
    if config.force:
        cmd.append("--force")

    started = time.time()
    stdout_path = logs_dir / f"{subject}.stdout.log"
    stderr_path = logs_dir / f"{subject}.stderr.log"
    with stdout_path.open("w", encoding="utf-8") as stdout, stderr_path.open("w", encoding="utf-8") as stderr:
        proc = subprocess.run(cmd, cwd=ROOT, stdout=stdout, stderr=stderr, text=True)
    row: Dict[str, object] = {
        "subject": subject,
        "target_repo": target_repo,
        "output_dir": str(subject_output),
        "stdout_log": str(stdout_path),
        "stderr_log": str(stderr_path),
        "returncode": proc.returncode,
        "elapsed_seconds": round(time.time() - started, 3),
        "status": "completed" if proc.returncode == 0 else "failed",
    }
    row.update(method_summary(subject_output, subject))
    return row


def aggregate(rows: Sequence[Dict[str, object]]) -> Dict[str, object]:
    complete = [row for row in rows if row.get("status") == "completed" and row.get("summary_exists")]

    def avg(key: str) -> float:
        values = [float(row.get(key, 0.0)) for row in complete]
        return round(mean(values), 6) if values else 0.0

    return {
        "subject_count": len(rows),
        "complete_subject_count": len(complete),
        "CER_mean": avg("CER"),
        "UPV_mean": avg("UPV"),
        "MRC_mean": avg("MRC"),
        "TSR_mean": avg("TSR"),
        "target_specific_reveal_rate_mean": avg("target_specific_reveal_rate"),
        "total_judgments": sum(int(row.get("judgment_count", 0)) for row in complete),
        "total_drops": sum(int(row.get("dropped_execution_count", 0)) for row in complete),
    }


def write_markdown(path: Path, rows: Sequence[Dict[str, object]], summary: Dict[str, object]) -> None:
    lines = [
        "# Extra Document SkillGauge Budget-5 Experiment",
        "",
        "This run uses the current five-property subject bundles generated from raw SkillsAuth skill packages.",
        "",
        "## Aggregate",
        "",
        "| subjects | complete | CER | UPV | MRC | TSR | target reveal | judgments | drops |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        "| {subject_count} | {complete_subject_count} | {CER_mean:.6f} | {UPV_mean:.6f} | {MRC_mean:.6f} | {TSR_mean:.6f} | {target_specific_reveal_rate_mean:.6f} | {total_judgments} | {total_drops} |".format(**summary),
        "",
        "## Per Skill",
        "",
        "| subject | status | CER | UPV | MRC | TSR | target reveal | judgments | drops | budget | stop |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for row in rows:
        if not row.get("summary_exists"):
            lines.append("| {0} | {1} | - | - | - | - | - | - | - | - | missing summary |".format(row.get("subject", ""), row.get("status", "")))
            continue
        lines.append(
            "| {subject} | {status} | {CER:.6f} | {UPV:.6f} | {MRC:.6f} | {TSR:.6f} | {target_specific_reveal_rate:.6f} | {judgment_count} | {dropped_execution_count} | {property_budget} | {stop_reason} |".format(**row)
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def run_extra_doc_suite(config: ExtraDocRunConfig) -> int:
    validate_subjects(config.subjects)
    config.output_root.mkdir(parents=True, exist_ok=True)
    rows: List[Dict[str, object]] = []
    progress_path = config.output_root / "progress.json"
    for subject in config.subjects:
        row = run_subject(config, subject)
        rows.append(row)
        write_json(progress_path, {"status": "running", "rows": rows, "summary": aggregate(rows)})
        if row["returncode"] != 0:
            write_json(progress_path, {"status": "failed", "failed_subject": subject, "rows": rows, "summary": aggregate(rows)})
            print(json.dumps({"status": "failed", "failed_subject": subject, "rows": rows}, indent=2, sort_keys=True))
            return int(row["returncode"])
    summary = aggregate(rows)
    write_json(config.output_root / "doc5_extra_skillgauge_b5_summary.json", {"rows": rows, "summary": summary})
    write_markdown(config.output_root / "doc5_extra_skillgauge_b5_summary.md", rows, summary)
    write_json(progress_path, {"status": "completed", "rows": rows, "summary": summary})
    print(json.dumps({"status": "completed", "rows": rows, "summary": summary}, indent=2, sort_keys=True))
    return 0
