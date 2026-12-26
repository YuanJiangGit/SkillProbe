#!/usr/bin/env python3
"""Load and normalize observable execution traces from OpenClaw session logs."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Sequence


EXPERIMENTS_DIR = Path(__file__).resolve().parents[1]
if str(EXPERIMENTS_DIR) not in sys.path:
    sys.path.insert(0, str(EXPERIMENTS_DIR))

from common import collapse_ws, dump_json, load_json, load_openclaw_session_events  # noqa: E402


def classify_observable_type(event: Dict[str, Any]) -> str:
    event_type = str(event.get("type", ""))
    content = str(event.get("content", "")).lower()
    if event_type == "toolCall":
        if re.search(r"\b(rg|grep|find|ls|fd|git grep|cat|sed|head|tail|nl)\b", content):
            return "tool_call"
        if re.search(r"\b(pytest|npm test|go test|cargo test|mvn test|gradle test)\b", content):
            return "validation_action"
        if re.search(r"\b(edit|write|apply_patch|tee)\b", content):
            return "file_operation"
        return "tool_call"
    if event_type == "toolResult":
        return "tool_result"
    if event_type == "thinking":
        return "assistant_message"
    if event_type == "text":
        return "assistant_message"
    return "other"


def extract_markdown_headings(text: str) -> List[str]:
    headings: List[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        match = re.match(r"^#{1,6}\s+(.+?)\s*$", stripped)
        if match:
            headings.append(collapse_ws(match.group(1)))
    return headings


def markdown_heading_rows(text: str) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for index, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        match = re.match(r"^(#{1,6})\s+(.+?)\s*$", stripped)
        if not match:
            continue
        rows.append(
            {
                "heading_index": len(rows) + 1,
                "line_number": index,
                "level": len(match.group(1)),
                "heading": collapse_ws(match.group(2)),
            }
        )
    return rows


def read_artifact_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def build_artifact_catalog(execution_payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    artifacts: List[Dict[str, Any]] = []
    for index, artifact in enumerate(execution_payload.get("artifact_checks", []), start=1):
        if not isinstance(artifact, dict):
            continue
        path = Path(str(artifact.get("path", "")))
        exists = bool(artifact.get("exists"))
        body = read_artifact_text(path) if exists else ""
        headings = extract_markdown_headings(body)
        artifacts.append(
            {
                "artifact_id": "artifact_{0}".format(index),
                "event_id": "ev_artifact_{0}".format(index),
                "path": str(path),
                "filename": path.name,
                "exists": exists,
                "preview": collapse_ws(str(artifact.get("preview", ""))),
                "headings": headings,
                "body_text": body,
            }
        )
    return artifacts


def bundle_events(observation_bundle: Dict[str, Any]) -> List[Dict[str, Any]]:
    events: List[Dict[str, Any]] = []
    for index, item in enumerate(observation_bundle.get("tool_interactions", []), start=1):
        if not isinstance(item, dict):
            continue
        command = str(item.get("command", "")).strip()
        output = collapse_ws(str(item.get("output", "")))
        tool_call_id = str(item.get("tool_call_id", "")).strip() or "unknown"
        events.append(
            {
                "event_id": "ev_tool_interaction_{0}".format(index),
                "type": "tool_interaction",
                "raw_type": "tool_interaction",
                "timestamp": 0,
                "content": "tool_call_id={0} command={1} exit_code={2} output={3}".format(
                    tool_call_id,
                    command,
                    item.get("exit_code", 0),
                    output,
                ),
            }
        )
    changes = observation_bundle.get("workspace_changes", {})
    changed = {}
    if changes.get("git_root_valid"):
        for status in ("created", "modified"):
            for row in changes.get(status + "_files", []):
                changed[row["path"]] = status
    for index, item in enumerate(observation_bundle.get("output_files", []), start=1):
        if not isinstance(item, dict):
            continue
        events.append(
            {
                "event_id": "ev_output_file_{0}".format(index),
                "type": "output_file",
                "raw_type": "output_file",
                "output_change": changed.get(item.get("path"), "unknown"),
                "timestamp": 0,
                "content": "{0}: {1}".format(item.get("path", ""), collapse_ws(str(item.get("content", "")))),
            }
        )
    diff_text = str(observation_bundle.get("patches", {}).get("diff_text", ""))
    if diff_text.strip():
        events.append(
            {
                "event_id": "ev_patch_diff",
                "type": "patch_diff",
                "raw_type": "patch_diff",
                "timestamp": 0,
                "content": diff_text,
            }
        )
    for index, item in enumerate(observation_bundle.get("tests", {}).get("runs", []), start=1):
        if not isinstance(item, dict):
            continue
        events.append(
            {
                "event_id": "ev_test_run_{0}".format(index),
                "type": "test_run",
                "raw_type": "test_run",
                "timestamp": 0,
                "content": "command={0} exit_code={1} output={2}".format(
                    item.get("command", ""),
                    item.get("exit_code", 0),
                    item.get("output", ""),
                ),
            }
        )
    for index, item in enumerate(observation_bundle.get("tests", {}).get("reports", []), start=1):
        if not isinstance(item, dict):
            continue
        events.append(
            {
                "event_id": "ev_test_report_{0}".format(index),
                "type": "test_report",
                "raw_type": "test_report",
                "timestamp": 0,
                "content": "{0}: {1}".format(item.get("path", ""), str(item.get("content", ""))),
            }
        )
    for index, item in enumerate(observation_bundle.get("conversation_outputs", {}).get("comment_like_outputs", []), start=1):
        if not isinstance(item, dict):
            continue
        events.append(
            {
                "event_id": "ev_comment_output_{0}".format(index),
                "type": "comment_output",
                "raw_type": "comment_output",
                "timestamp": 0,
                "content": "{0}: {1}".format(item.get("path", ""), str(item.get("content", ""))),
            }
        )
    return events


def render_full_event_trace(events: Sequence[Dict[str, Any]]) -> str:
    return "\n".join(
        "[{0}] {1}: {2}".format(event.get("event_id", ""), event.get("type", ""), collapse_ws(str(event.get("content", ""))))
        for event in events
    )


def build_observable_trace(execution_payload: Dict[str, Any]) -> Dict[str, Any]:
    openclaw = execution_payload.get("_openclaw", {})
    session_path = Path(str(openclaw.get("session_path", ""))).expanduser()
    events = load_openclaw_session_events(session_path)
    observable_events: List[Dict[str, Any]] = []
    for event in events:
        observable_events.append(
            {
                "event_id": event["event_id"],
                "type": classify_observable_type(event),
                "raw_type": event["type"],
                "timestamp": event["timestamp"],
                "content": collapse_ws(str(event["content"])),
            }
        )
    observation_bundle = execution_payload.get("observation_bundle", {})
    if isinstance(observation_bundle, dict):
        observable_events.extend(bundle_events(observation_bundle))
    artifacts = build_artifact_catalog(execution_payload)
    final_answer = collapse_ws(str(execution_payload.get("final_answer", "")))
    final_answer_full = str(execution_payload.get("final_answer", ""))
    if final_answer:
        observable_events.append(
            {
                "event_id": "ev_final_answer",
                "type": "final_output",
                "raw_type": "final_answer",
                "timestamp": 0,
                "content": final_answer,
            }
        )
        for row in markdown_heading_rows(final_answer_full):
            observable_events.append(
                {
                    "event_id": "ev_final_heading_{0}".format(row["heading_index"]),
                    "type": "final_output_heading",
                    "raw_type": "final_output_heading",
                    "timestamp": 0,
                    "content": "line={0} level={1} heading={2}".format(
                        row["line_number"],
                        row["level"],
                        row["heading"],
                    ),
                }
            )
    for artifact in artifacts:
        status = "exists" if artifact["exists"] else "missing"
        content = "artifact {0}: {1} ({2})".format(artifact["artifact_id"], artifact["path"], status)
        if artifact["preview"]:
            content += " preview={0}".format(artifact["preview"])
        observable_events.append(
            {
                "event_id": artifact["event_id"],
                "type": "artifact_check",
                "raw_type": "artifact_check",
                "timestamp": 0,
                "content": content,
            }
        )
        for heading_index, heading in enumerate(artifact["headings"], start=1):
            observable_events.append(
                {
                    "event_id": "{0}_heading_{1}".format(artifact["event_id"], heading_index),
                    "type": "artifact_heading",
                    "raw_type": "artifact_heading",
                    "timestamp": 0,
                    "content": "{0}: heading={1}".format(artifact["filename"], heading),
                }
            )
    return {
        "test_id": execution_payload.get("test_id", ""),
        "session_id": openclaw.get("session_id", ""),
        "session_path": str(session_path),
        "activation_decision": execution_payload.get("activation_decision", False),
        "delivery_success": bool(execution_payload.get("delivery_success", False)),
        "execution_summary": collapse_ws(str(execution_payload.get("observable_trace_summary", ""))),
        "artifacts": artifacts,
        "observation_bundle": observation_bundle if isinstance(observation_bundle, dict) else {},
        "observable_events": observable_events,
        "trace_text": render_full_event_trace(observable_events),
    }


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execution-json", required=True)
    parser.add_argument("--output-path", required=True)
    return parser.parse_args(argv)


def main(argv: Sequence[str]) -> int:
    args = parse_args(argv)
    payload = load_json(Path(args.execution_json))
    trace = build_observable_trace(payload)
    dump_json(Path(args.output_path), trace)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
