#!/usr/bin/env python3
"""Execution helpers for running skill tests through OpenClaw."""

from __future__ import annotations

import json
import re
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, Sequence


EXPERIMENTS_DIR = Path(__file__).resolve().parents[1]
if str(EXPERIMENTS_DIR) not in sys.path:
    sys.path.insert(0, str(EXPERIMENTS_DIR))

from common import OpenClawRunner, collapse_ws, dump_json, load_openclaw_session_events, validate_q_only_test_case  # noqa: E402
from execution.observation_bundle import build_observation_bundle  # noqa: E402


def _short_skill_material(skill_material: str, limit: int = 2400) -> str:
    text = str(skill_material).strip()
    if len(text) <= limit:
        return text
    return text[:limit].rstrip() + "\n...[truncated skill spec excerpt]..."


def _native_skill_slash(skill_model: Dict[str, Any]) -> str:
    skill_name = str(skill_model.get("skill_name", "")).strip()
    if not skill_name:
        return ""
    slug = re.sub(r"\s+", "-", skill_name.strip().lower())
    return "/{0}".format(slug)


def build_execution_prompt(
    skill_model: Dict[str, Any],
    test_case: Dict[str, Any],
    skill_material: str | None = None,
    native_skill_loaded: bool = False,
) -> str:
    validate_q_only_test_case(test_case, "execution prompt test {0}".format(test_case.get("test_id", "")))
    expected_artifacts = expected_artifacts_for_skill(skill_model)
    repository_oriented = bool(expected_artifacts)
    user_request = str(test_case.get("q", "")).strip()
    slash_command = _native_skill_slash(skill_model)
    if native_skill_loaded and slash_command:
        prompt = [
            "Use the native skill {0} immediately.".format(slash_command),
            "Do not restate the plan; start the real skill workflow now.",
            "",
            "User request:",
            user_request,
            "",
            "Execution constraints:",
            "- Work in the repository path provided by the caller." if repository_oriented else "- Use repository access only if needed.",
            "- Perform the task itself; do not return a JSON report.",
            "- Keep the final chat response brief.",
        ]
        if expected_artifacts:
            prompt.extend(
                [
                    "- Create these repository-root deliverables if the skill succeeds: {0}.".format(", ".join(expected_artifacts)),
                ]
            )
        return "\n".join(prompt)
    prompt = [
        "Execute the target skill on the following test case.",
        "Execute the skill according to its original specification material.",
        "",
        "Skill:",
        "{0} ({1})".format(skill_model["skill_name"], skill_model["skill_id"]),
        skill_model["description"],
        "",
        "User request:",
        user_request,
    ]
    if skill_material and not native_skill_loaded:
        prompt.extend(["", "Skill specification excerpt:", _short_skill_material(skill_material)])
    prompt.extend(
        [
            "",
            "Execution constraints:",
            "- Work in the repository path provided by the caller." if repository_oriented else "- Use repository access only if needed.",
            "- Perform the task itself; do not return a JSON report.",
            "- Keep the final chat response brief.",
        ]
    )
    if expected_artifacts:
        prompt.extend(
            [
                "- Create these repository-root deliverables if the skill succeeds: {0}.".format(", ".join(expected_artifacts)),
            ]
        )
    return "\n".join(prompt)


def infer_activation_decision(test_case: Dict[str, Any], final_answer: str, expected_artifacts: Sequence[str], execution_repo: Path) -> bool:
    found = any((execution_repo / name).exists() for name in expected_artifacts)
    return activation_from_observations(test_case, final_answer, found)


def activation_from_observations(test_case: Dict[str, Any], final_answer: str,
                                 expected_artifact_exists: bool) -> bool:
    """Shared by live execution and offline replay of expected-artifact checks."""
    text = " ".join(str(test_case.get(key, "")) for key in ["title", "q"]).lower()
    skill_triggered = "repo-story-time" in text or "repository_summary.md" in text or "the_story_of_this_repo.md" in text
    return expected_artifact_exists or bool(final_answer.strip()) or skill_triggered


def summarize_observable_trace(session_path: Path) -> str:
    events = load_openclaw_session_events(session_path)
    tool_calls = 0
    writes = 0
    final_messages = 0
    for event in events:
        event_type = str(event.get("type", "")).strip()
        content = str(event.get("content", "")).strip()
        if event_type == "toolCall":
            tool_calls += 1
            if re.search(r"\b(write|editFiles|apply_patch|tee)\b", content):
                writes += 1
        elif event_type == "text" and content:
            final_messages += 1
    return collapse_ws(
        "observable execution included {0} tool calls, {1} write-like operations, and {2} assistant text messages.".format(
            tool_calls,
            writes,
            final_messages,
        )
    )


def collect_evidence_references(execution_repo: Path, expected_artifacts: Sequence[str]) -> list[str]:
    refs: list[str] = []
    for name in expected_artifacts:
        path = execution_repo / name
        if path.exists():
            refs.append(str(path))
    return refs


def execution_notes(payload: Dict[str, Any]) -> str:
    mode = str(payload.get("skill_loading_mode", "")).strip() or "unknown"
    success = bool(payload.get("delivery_success", False))
    return "execution reconstructed from observable logs and artifacts; skill_loading_mode={0}; delivery_success={1}".format(
        mode,
        str(success).lower(),
    )


def run_execution(
    runner: OpenClawRunner,
    skill_model: Dict[str, Any],
    test_case: Dict[str, Any],
    target_repo: Path,
    output_path: Path,
    skill_material: str | None = None,
    native_skill_loaded: bool = False,
) -> Dict[str, Any]:
    validate_q_only_test_case(test_case, "execution test {0}".format(test_case.get("test_id", "")))
    execution_repo = prepare_execution_repo(target_repo, output_path, test_case)
    response = runner.run_text(
        prompt=build_execution_prompt(
            skill_model,
            test_case,
            skill_material,
            native_skill_loaded=native_skill_loaded,
        ),
        output_path=output_path,
        workdir_hint=execution_repo,
        session_prefix="execution",
    )
    payload: Dict[str, Any] = {
        "activation_decision": False,
        "final_answer": str(response.get("text", "")).strip(),
        "evidence_references": [],
        "observable_trace_summary": "",
        "notes": "",
        "_openclaw": response.get("_openclaw", {}),
    }
    payload["test_id"] = test_case.get("test_id", "")
    payload["expected_artifacts"] = expected_artifacts_for_skill(skill_model)
    payload["source_target_repo"] = str(target_repo)
    payload["execution_target_repo"] = str(execution_repo)
    payload["activation_decision"] = infer_activation_decision(test_case, payload["final_answer"], payload["expected_artifacts"], execution_repo)
    payload["evidence_references"] = collect_evidence_references(execution_repo, payload["expected_artifacts"])
    payload["observable_trace_summary"] = summarize_observable_trace(Path(str(payload.get("_openclaw", {}).get("session_path", ""))).expanduser())
    payload["artifact_checks"] = collect_artifact_checks(execution_repo, payload["expected_artifacts"])
    payload["delivery_success"] = execution_delivery_success(payload)
    payload["skill_loading_mode"] = detect_skill_loading_mode(payload, skill_model)
    payload["observation_bundle"] = build_observation_bundle(payload)
    payload["notes"] = execution_notes(payload)
    dump_json(output_path, payload)
    return payload


def prepare_execution_repo(target_repo: Path, output_path: Path, test_case: Dict[str, Any]) -> Path:
    sandbox_root = output_path.parent.parent / "execution_workspaces"
    test_id = str(test_case.get("test_id", output_path.stem)).strip() or output_path.stem
    execution_repo = sandbox_root / test_id / target_repo.name
    if execution_repo.exists():
        shutil.rmtree(execution_repo.parent)
    execution_repo.parent.mkdir(parents=True, exist_ok=True)
    # Preserve .git so history-aware skills can inspect the real repository evolution.
    shutil.copytree(target_repo, execution_repo, symlinks=True, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
    return execution_repo


def expected_artifacts_for_skill(skill_model: Dict[str, Any]) -> list[str]:
    skill_id = str(skill_model.get("skill_id", "")).strip().lower()
    skill_name = str(skill_model.get("skill_name", "")).strip().lower()
    if "repo_story_time" in skill_id or "repo-story-time" in skill_name:
        return ["REPOSITORY_SUMMARY.md", "THE_STORY_OF_THIS_REPO.md"]
    return []


def collect_artifact_checks(target_repo: Path, filenames: Sequence[str]) -> list[Dict[str, Any]]:
    checks: list[Dict[str, Any]] = []
    for name in filenames:
        path = target_repo / name
        exists = path.exists()
        preview = ""
        if exists:
            try:
                preview = path.read_text(encoding="utf-8", errors="replace")[:500]
            except OSError:
                preview = ""
        checks.append(
            {
                "path": str(path),
                "exists": exists,
                "preview": collapse_ws(preview),
            }
        )
    return checks


def execution_delivery_success(payload: Dict[str, Any]) -> bool:
    basic_success = bool(payload.get("activation_decision")) and bool(str(payload.get("final_answer", "")).strip())
    artifact_checks = payload.get("artifact_checks", [])
    if not isinstance(artifact_checks, list) or not artifact_checks:
        return basic_success
    return basic_success and all(bool(item.get("exists")) for item in artifact_checks if isinstance(item, dict))


def detect_skill_loading_mode(payload: Dict[str, Any], skill_model: Dict[str, Any]) -> str:
    entries = payload.get("_openclaw", {}).get("response_meta", {}).get("systemPromptReport", {}).get("skills", {}).get("entries", [])
    skill_id = str(skill_model.get("skill_id", "")).strip().lower()
    skill_name = str(skill_model.get("skill_name", "")).strip().lower()
    for item in entries if isinstance(entries, list) else []:
        name = str(item.get("name", "")).strip().lower()
        if skill_id and skill_id in name:
            return "native_skill_loaded"
        if skill_name and skill_name in name:
            return "native_skill_loaded"
    return "prompt_injected_only"


def main(argv: Sequence[str]) -> int:
    raise SystemExit("Use this module via the orchestration scripts.")


if __name__ == "__main__":
    main(sys.argv[1:])
