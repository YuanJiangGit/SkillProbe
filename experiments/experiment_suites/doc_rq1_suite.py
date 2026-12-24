"""Dedicated runners for document-skill SkillGauge experiments."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from statistics import mean
from typing import Dict, List, Sequence

from .doc_subjects import DEFAULT_DOC_SUBJECTS, DOC_SUBJECT_TARGETS, LEGACY_REVIEWED60_RESULT_ROOTS


ROOT = Path(__file__).resolve().parents[2]
EXPERIMENTS = ROOT / "experiments"


@dataclass
class DocRunConfig:
    output_root: Path
    subjects: List[str] = field(default_factory=lambda: list(DEFAULT_DOC_SUBJECTS))
    methods: List[str] = field(default_factory=lambda: ["skillgauge"])
    property_budget: int = 5
    target_property_count: int = 5
    openclaw_timeout_seconds: int = 720
    gpt_timeout_seconds: int = 360
    max_drop_ratio: float = 0.4
    max_generation_attempts: int = 40
    bootstrap_legacy_reviewed60: bool = True
    refresh_bootstrap: bool = False
    force: bool = False
    resume_existing: bool = True


def write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _load_json(path: Path) -> Dict[str, object]:
    return json.loads(path.read_text(encoding="utf-8"))


def _validate_subjects(subjects: Sequence[str]) -> None:
    unknown = [subject for subject in subjects if subject not in DOC_SUBJECT_TARGETS]
    if unknown:
        raise ValueError("Unknown document subjects: " + ", ".join(unknown))


def prepare_reviewed60_doc_subjects(subjects: Sequence[str], staged_root: Path) -> Path:
    """Create a reproducible subject directory using the reviewed60 doc properties.

    The live `experiments/subjects/*/properties.json` files have since moved to
    the balanced45 property set. The table in the paper's doc-skill row uses the
    older reviewed60 doc property set, stored as
    `properties.old_before_balanced45.json` and matching seed files. This staging
    step prevents later subject edits from changing the doc experiment.
    """

    staged_root.mkdir(parents=True, exist_ok=True)
    manifest: Dict[str, object] = {"subjects": {}}
    for subject in subjects:
        source = EXPERIMENTS / "subjects" / subject
        target = staged_root / subject
        target.mkdir(parents=True, exist_ok=True)
        for filename in ["skill_package.json", "contracts.json", "README.md"]:
            src = source / filename
            if src.exists():
                shutil.copy2(src, target / filename)
        props = source / "properties.old_before_balanced45.json"
        seeds = source / "seed_tests.old_before_balanced45.json"
        if not props.exists() or not seeds.exists():
            raise FileNotFoundError("Missing reviewed60 doc property/seed files for {0}".format(subject))
        shutil.copy2(props, target / "properties.json")
        shutil.copy2(seeds, target / "seed_tests.json")
        manifest["subjects"][subject] = {
            "source_subject_dir": str(source),
            "properties": str(props),
            "seed_tests": str(seeds),
            "staged_subject_dir": str(target),
        }
    write_json(staged_root / "doc_reviewed60_staging_manifest.json", manifest)
    return staged_root


def bootstrap_legacy_result(subject: str, subject_output: Path, refresh: bool = False) -> str:
    source = ROOT / LEGACY_REVIEWED60_RESULT_ROOTS[subject]
    if not source.exists():
        raise FileNotFoundError("Legacy reviewed60 result not found for {0}: {1}".format(subject, source))
    if subject_output.exists() and refresh:
        shutil.rmtree(subject_output)
    if not subject_output.exists():
        shutil.copytree(source, subject_output)
        repair_legacy_resume_metadata(subject_output, subject)
        return "copied"
    repair_legacy_resume_metadata(subject_output, subject)
    return "already_present"


def repair_legacy_resume_metadata(subject_output: Path, subject: str, method: str = "skillgauge") -> None:
    """Backfill q-only metadata missing from early reviewed60 judgments.

    The reviewed60 b1 doc outputs were produced before judgments recorded
    `target_property_id`, `source_test_id`, and `is_seed_case`. Current resume
    logic uses those fields to decide which property still needs generation, so
    the old judgments must be repaired from `corpus.json` before resuming.
    """

    method_dir = subject_output / "run_001" / "subjects" / subject / "methods" / method
    corpus_path = method_dir / "corpus.json"
    judgments_dir = method_dir / "judgments"
    if not corpus_path.exists() or not judgments_dir.exists():
        return
    corpus = _load_json(corpus_path)
    if not isinstance(corpus, list):
        return
    by_test_id: Dict[str, Dict[str, object]] = {
        str(item.get("test_id", "")).strip(): item
        for item in corpus
        if isinstance(item, dict) and str(item.get("test_id", "")).strip()
    }
    for judgment_path in sorted(judgments_dir.glob("*.json")):
        payload = _load_json(judgment_path)
        if not isinstance(payload, dict):
            continue
        test_id = str(payload.get("test_id", "")).strip() or judgment_path.stem
        record = by_test_id.get(test_id, {})
        changed = False
        if not str(payload.get("test_id", "")).strip():
            payload["test_id"] = test_id
            changed = True
        for key in ["target_property_id", "source_test_id"]:
            value = str(payload.get(key, "")).strip()
            fallback = str(record.get(key, "")).strip()
            if not value and fallback:
                payload[key] = fallback
                changed = True
        if "is_seed_case" not in payload and "is_seed_case" in record:
            payload["is_seed_case"] = bool(record.get("is_seed_case", False))
            changed = True
        if changed:
            write_json(judgment_path, payload)


def _subject_method_summary(subject_output: Path, subject: str, method: str = "skillgauge") -> Dict[str, object]:
    path = subject_output / "run_001" / "subjects" / subject / "methods" / method / "method_summary.json"
    if not path.exists():
        return {"summary_path": str(path), "summary_exists": False}
    summary = _load_json(path)
    return {
        "summary_path": str(path),
        "summary_exists": True,
        "judgment_count": int(summary.get("judgment_count", 0)),
        "attempted_execution_count": int(summary.get("attempted_execution_count", 0)),
        "dropped_execution_count": int(summary.get("dropped_execution_count", 0)),
        "drop_ratio": float(summary.get("drop_ratio", 0.0)),
        "stop_reason": str(summary.get("stop_reason", "")),
        "property_budget": int(summary.get("property_budget", 0)),
        "max_attempts_including_seed": int(summary.get("max_attempts_including_seed", 0)),
        "CER": float(summary.get("property_metrics", {}).get("CER", 0.0)),
        "UPV": float(summary.get("property_metrics", {}).get("UPV", 0.0)),
        "MRC": float(summary.get("property_metrics", {}).get("MRC", 0.0)),
        "TSR": float(summary.get("task_baseline", {}).get("task_success_rate", 0.0)),
        "target_specific_reveal_rate": float(summary.get("target_specific_reveal_rate", 0.0)),
    }


def run_doc_subject(config: DocRunConfig, subject: str, staged_subjects_dir: Path) -> Dict[str, object]:
    _validate_subjects([subject])
    subject_output = config.output_root / subject
    bootstrap_status = "disabled"
    if config.bootstrap_legacy_reviewed60:
        bootstrap_status = bootstrap_legacy_result(subject, subject_output, refresh=config.refresh_bootstrap)
    if config.force and subject_output.exists():
        shutil.rmtree(subject_output)
        bootstrap_status = "removed_by_force"

    target_repo = DOC_SUBJECT_TARGETS[subject]
    logs_dir = config.output_root / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    cmd: List[str] = [
        sys.executable,
        "experiments/scripts/run_rq1.py",
        "--subjects-dir",
        str(staged_subjects_dir),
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

    stdout_path = logs_dir / f"{subject}.stdout.log"
    stderr_path = logs_dir / f"{subject}.stderr.log"
    started = time.time()
    with stdout_path.open("w", encoding="utf-8") as stdout, stderr_path.open("w", encoding="utf-8") as stderr:
        proc = subprocess.run(cmd, cwd=ROOT, stdout=stdout, stderr=stderr, text=True)
    row: Dict[str, object] = {
        "subject": subject,
        "target_repo": target_repo,
        "output_dir": str(subject_output),
        "stdout_log": str(stdout_path),
        "stderr_log": str(stderr_path),
        "bootstrap_status": bootstrap_status,
        "returncode": proc.returncode,
        "elapsed_seconds": round(time.time() - started, 3),
        "status": "completed" if proc.returncode == 0 else "failed",
    }
    row.update(_subject_method_summary(subject_output, subject, method=config.methods[0] if config.methods else "skillgauge"))
    return row


def aggregate(rows: Sequence[Dict[str, object]]) -> Dict[str, object]:
    complete = [row for row in rows if row.get("status") == "completed" and row.get("summary_exists")]

    def avg(key: str) -> float:
        vals = [float(row.get(key, 0.0)) for row in complete]
        return round(mean(vals), 6) if vals else 0.0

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
        "# Document SkillGauge Reviewed60 Budget-5 Experiment",
        "",
        "This run uses the reviewed60 document-skill property set staged from `properties.old_before_balanced45.json` and `seed_tests.old_before_balanced45.json`.",
        "",
        "## Aggregate",
        "",
        "| subjects | complete | CER | UPV | MRC | TSR | target reveal | judgments | drops |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        "| {subject_count} | {complete_subject_count} | {CER_mean:.6f} | {UPV_mean:.6f} | {MRC_mean:.6f} | {TSR_mean:.6f} | {target_specific_reveal_rate_mean:.6f} | {total_judgments} | {total_drops} |".format(**summary),
        "",
        "## Per Skill",
        "",
        "| subject | status | CER | UPV | MRC | TSR | target reveal | judgments | drops | budget | bootstrap | stop |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|",
    ]
    for row in rows:
        if not row.get("summary_exists"):
            lines.append("| {0} | {1} | - | - | - | - | - | - | - | - | {2} | missing summary |".format(row.get("subject", ""), row.get("status", ""), row.get("bootstrap_status", "")))
            continue
        lines.append(
            "| {subject} | {status} | {CER:.6f} | {UPV:.6f} | {MRC:.6f} | {TSR:.6f} | {target_specific_reveal_rate:.6f} | {judgment_count} | {dropped_execution_count} | {property_budget} | {bootstrap_status} | {stop_reason} |".format(**row)
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def run_doc_suite(config: DocRunConfig) -> int:
    _validate_subjects(config.subjects)
    config.output_root.mkdir(parents=True, exist_ok=True)
    staged_subjects_dir = prepare_reviewed60_doc_subjects(
        config.subjects,
        config.output_root / "_staged_subjects_reviewed60",
    )
    progress_path = config.output_root / "progress.json"
    rows: List[Dict[str, object]] = []
    for subject in config.subjects:
        row = run_doc_subject(config, subject, staged_subjects_dir)
        rows.append(row)
        write_json(progress_path, {"status": "running", "rows": rows, "summary": aggregate(rows)})
        if row["returncode"] != 0:
            write_json(progress_path, {"status": "failed", "failed_subject": subject, "rows": rows, "summary": aggregate(rows)})
            print(json.dumps({"status": "failed", "failed_subject": subject, "rows": rows}, indent=2, sort_keys=True))
            return int(row["returncode"])
    summary = aggregate(rows)
    write_json(config.output_root / "doc_skillgauge_reviewed60_b5_summary.json", {"rows": rows, "summary": summary})
    write_markdown(config.output_root / "doc_skillgauge_reviewed60_b5_summary.md", rows, summary)
    write_json(progress_path, {"status": "completed", "rows": rows, "summary": summary})
    print(json.dumps({"status": "completed", "rows": rows, "summary": summary}, indent=2, sort_keys=True))
    return 0
