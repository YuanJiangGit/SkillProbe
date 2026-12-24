#!/usr/bin/env python3
"""Build a generic observation bundle from a skill execution."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any, Dict, List


TEXT_SUFFIXES = {
    ".md",
    ".txt",
    ".rst",
    ".json",
    ".yaml",
    ".yml",
    ".toml",
    ".ini",
    ".cfg",
    ".py",
    ".js",
    ".ts",
    ".tsx",
    ".jsx",
    ".java",
    ".go",
    ".rs",
    ".sh",
    ".zsh",
    ".bash",
    ".xml",
    ".html",
    ".css",
    ".sql",
    ".csv",
}

TEST_COMMAND_PATTERNS = [
    "pytest",
    "python -m pytest",
    "npm test",
    "pnpm test",
    "yarn test",
    "go test",
    "cargo test",
    "mvn test",
    "gradle test",
    "ctest",
    "tox",
]

TEST_REPORT_PATTERNS = [
    "junit",
    "pytest",
    "test-result",
    "test_report",
    "surefire",
    ".trx",
    "coverage",
]

COMMENT_LIKE_NAMES = [
    "comment",
    "review",
    "reply",
    "pr",
    "pull_request",
]


def collapse_ws(text: str) -> str:
    return " ".join(text.split())


def _is_text_file(path: Path) -> bool:
    return path.suffix.lower() in TEXT_SUFFIXES


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _run_git(args: List[str], cwd: Path) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(
            ["git"] + args,
            cwd=str(cwd),
            text=True,
            capture_output=True,
            check=False,
        )
    except OSError:
        return None


def _empty_changed_files(reason: str = "") -> Dict[str, Any]:
    return {
        "git_available": False,
        "git_root_valid": False,
        "git_root": "",
        "git_status_reason": reason,
        "status_entries": [],
        "created_files": [],
        "modified_files": [],
        "deleted_files": [],
        "renamed_files": [],
        "diff_text": "",
    }


def _safe_relative_path(path: Path, root: Path) -> str:
    try:
        resolved = path.resolve()
        resolved.relative_to(root.resolve())
    except (OSError, ValueError):
        return ""
    return str(resolved.relative_to(root.resolve()))


def _load_session_messages(session_path: Path) -> List[Dict[str, Any]]:
    if not session_path.exists():
        return []
    records: List[Dict[str, Any]] = []
    for line in session_path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(entry, dict):
            records.append(entry)
    return records


def _collect_tool_interactions(session_path: Path) -> List[Dict[str, Any]]:
    records = _load_session_messages(session_path)
    calls: Dict[str, Dict[str, Any]] = {}
    interactions: List[Dict[str, Any]] = []
    for record in records:
        message = record.get("message", {})
        if not isinstance(message, dict):
            continue
        role = str(message.get("role", ""))
        content_items = message.get("content", [])
        if role == "assistant":
            for item in content_items if isinstance(content_items, list) else []:
                if not isinstance(item, dict) or item.get("type") != "toolCall":
                    continue
                tool_call_id = str(item.get("id", "")).strip()
                args = item.get("arguments", {})
                calls[tool_call_id] = {
                    "tool_call_id": tool_call_id,
                    "tool_name": str(item.get("name", "")),
                    "command": str(args.get("command", "")) if isinstance(args, dict) else "",
                    "file_path": str(args.get("file_path", "")) if isinstance(args, dict) else "",
                    "timestamp": str(record.get("timestamp", "")),
                }
        elif role == "toolResult":
            tool_call_id = str(message.get("toolCallId", "")).strip()
            details = message.get("details", {})
            content_text = ""
            if isinstance(details, dict):
                content_text = str(details.get("aggregated", ""))
            if not content_text and isinstance(content_items, list):
                content_text = "\n".join(
                    str(item.get("text", ""))
                    for item in content_items
                    if isinstance(item, dict) and item.get("text") is not None
                )
            interaction = dict(calls.get(tool_call_id, {}))
            interaction.update(
                {
                    "tool_call_id": tool_call_id,
                    "tool_name": interaction.get("tool_name", str(message.get("toolName", ""))),
                    "timestamp": str(record.get("timestamp", "")),
                    "exit_code": int(details.get("exitCode", 0)) if isinstance(details, dict) and details.get("exitCode") is not None else 0,
                    "duration_ms": int(details.get("durationMs", 0)) if isinstance(details, dict) and details.get("durationMs") is not None else 0,
                    "output": content_text,
                    "is_error": bool(message.get("isError", False)),
                    "cwd": str(details.get("cwd", "")) if isinstance(details, dict) else "",
                }
            )
            interactions.append(interaction)
    return interactions


def _collect_changed_files(execution_repo: Path) -> Dict[str, Any]:
    result: Dict[str, Any] = _empty_changed_files()
    execution_repo = execution_repo.resolve()
    root_proc = _run_git(["rev-parse", "--show-toplevel"], execution_repo)
    if root_proc is None or root_proc.returncode != 0:
        return _collect_workspace_files_without_git(execution_repo)
    git_root = Path(root_proc.stdout.strip()).expanduser().resolve()
    result["git_root"] = str(git_root)
    if git_root != execution_repo:
        # Do not let git discover a parent repository outside the per-test
        # workspace. Otherwise framework files can be misclassified as skill
        # artifacts and poison checker evidence.
        fallback = _collect_workspace_files_without_git(execution_repo)
        fallback["git_available"] = True
        fallback["git_root_valid"] = False
        fallback["git_root"] = str(git_root)
        fallback["git_status_reason"] = "git_root_outside_execution_repo"
        return fallback
    status_proc = _run_git(["status", "--short"], execution_repo)
    if status_proc is None or status_proc.returncode != 0:
        return result
    result["git_available"] = True
    result["git_root_valid"] = True
    status_lines = [line for line in status_proc.stdout.splitlines() if line.strip()]
    result["status_entries"] = status_lines
    for line in status_lines:
        code = line[:2]
        path_text = line[3:].strip()
        entry = {"status": code, "path": path_text}
        if "??" in code or "A" in code:
            result["created_files"].append(entry)
        elif "D" in code:
            result["deleted_files"].append(entry)
        elif "R" in code:
            result["renamed_files"].append(entry)
        else:
            result["modified_files"].append(entry)
    diff_proc = _run_git(["diff", "--no-ext-diff", "--binary", "HEAD"], execution_repo)
    if diff_proc is not None and diff_proc.returncode == 0:
        result["diff_text"] = diff_proc.stdout
    return result


def _collect_workspace_files_without_git(execution_repo: Path) -> Dict[str, Any]:
    result = _empty_changed_files("no_valid_git_root")
    if not execution_repo.exists():
        return result
    for path in sorted(execution_repo.rglob("*")):
        if path.is_dir() or not _is_text_file(path):
            continue
        rel = _safe_relative_path(path, execution_repo)
        if not rel:
            continue
        if any(part in {".git", "__pycache__", ".pytest_cache"} for part in Path(rel).parts):
            continue
        result["created_files"].append({"status": "workspace", "path": rel})
    result["status_entries"] = ["workspace {0}".format(item["path"]) for item in result["created_files"]]
    return result


def _collect_output_files(execution_repo: Path, file_entries: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    outputs: List[Dict[str, Any]] = []
    root = execution_repo.resolve()
    for entry in file_entries:
        relative_path = str(entry.get("path", "")).strip()
        if not relative_path:
            continue
        path = (execution_repo / relative_path).resolve()
        safe_relative = _safe_relative_path(path, root)
        if not safe_relative:
            continue
        if not path.exists() or path.is_dir():
            continue
        if not _is_text_file(path):
            continue
        text = _read_text(path)
        outputs.append(
            {
                "path": safe_relative,
                "filename": path.name,
                "kind": "text_file",
                "content": text,
            }
        )
    return outputs


def _looks_like_test_command(command: str) -> bool:
    lowered = command.lower()
    return any(pattern in lowered for pattern in TEST_COMMAND_PATTERNS)


def _collect_test_runs(interactions: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    runs: List[Dict[str, Any]] = []
    for item in interactions:
        command = str(item.get("command", "")).strip()
        if not command or not _looks_like_test_command(command):
            continue
        runs.append(
            {
                "tool_call_id": item.get("tool_call_id", ""),
                "command": command,
                "exit_code": item.get("exit_code", 0),
                "duration_ms": item.get("duration_ms", 0),
                "output": str(item.get("output", "")),
                "cwd": str(item.get("cwd", "")),
                "is_error": bool(item.get("is_error", False)),
            }
        )
    return runs


def _collect_test_reports(execution_repo: Path) -> List[Dict[str, Any]]:
    reports: List[Dict[str, Any]] = []
    for path in sorted(execution_repo.rglob("*")):
        if path.is_dir():
            continue
        name = path.name.lower()
        if not any(pattern in name for pattern in TEST_REPORT_PATTERNS):
            continue
        if not _is_text_file(path):
            continue
        reports.append(
            {
                "path": str(path.relative_to(execution_repo)),
                "filename": path.name,
                "content": _read_text(path),
            }
        )
    return reports


def _collect_comment_outputs(output_files: List[Dict[str, Any]], final_answer: str) -> List[Dict[str, Any]]:
    comments: List[Dict[str, Any]] = []
    for item in output_files:
        filename = str(item.get("filename", "")).lower()
        path = str(item.get("path", "")).lower()
        if any(token in filename or token in path for token in COMMENT_LIKE_NAMES):
            comments.append(
                {
                    "path": item.get("path", ""),
                    "filename": item.get("filename", ""),
                    "content": item.get("content", ""),
                }
            )
    if final_answer.strip():
        comments.append(
            {
                "path": "<final_response>",
                "filename": "<final_response>",
                "content": final_answer,
            }
        )
    return comments


def build_observation_bundle(execution_payload: Dict[str, Any]) -> Dict[str, Any]:
    session_path = Path(str(execution_payload.get("_openclaw", {}).get("session_path", ""))).expanduser()
    execution_repo = Path(str(execution_payload.get("execution_target_repo", ""))).expanduser()
    source_repo = Path(str(execution_payload.get("source_target_repo", ""))).expanduser()
    interactions = _collect_tool_interactions(session_path)
    changed = _collect_changed_files(execution_repo) if execution_repo.exists() else {
        "git_available": False,
        "status_entries": [],
        "created_files": [],
        "modified_files": [],
        "deleted_files": [],
        "renamed_files": [],
        "diff_text": "",
    }
    output_files = _collect_output_files(execution_repo, changed["created_files"] + changed["modified_files"]) if execution_repo.exists() else []
    test_runs = _collect_test_runs(interactions)
    test_reports = _collect_test_reports(execution_repo) if execution_repo.exists() else []
    final_answer = str(execution_payload.get("final_answer", ""))
    comment_outputs = _collect_comment_outputs(output_files, final_answer)
    return {
        "source_repo": str(source_repo),
        "execution_repo": str(execution_repo),
        "tool_interactions": interactions,
        "workspace_changes": changed,
        "output_files": output_files,
        "patches": {
            "git_available": bool(changed.get("git_available")),
            "diff_text": str(changed.get("diff_text", "")),
        },
        "tests": {
            "runs": test_runs,
            "reports": test_reports,
        },
        "conversation_outputs": {
            "final_answer": final_answer,
            "comment_like_outputs": comment_outputs,
        },
        "evidence_channels": {
            "files": bool(output_files),
            "patches": bool(str(changed.get("diff_text", "")).strip()),
            "tests": bool(test_runs or test_reports),
            "conversation": bool(final_answer.strip()),
        },
    }
