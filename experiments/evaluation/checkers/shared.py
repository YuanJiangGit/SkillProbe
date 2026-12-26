"""Shared helpers for deterministic property checkers."""

from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Sequence, Tuple


PASS = "pass"
FAIL = "fail"
NA = "na"


def normalize_text(text: str) -> str:
    return " ".join(str(text).split()).strip()


def lower_text(text: str) -> str:
    return normalize_text(text).lower()


def artifact_map(trace: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    output: Dict[str, Dict[str, Any]] = {}
    for item in trace.get("artifacts", []):
        if not isinstance(item, dict):
            continue
        filename = str(item.get("filename", "")).strip()
        if filename:
            output[filename] = item
        path = str(item.get("path", "")).strip()
        if path:
            output[path] = item
    return output


def observable_events(trace: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [item for item in trace.get("observable_events", []) if isinstance(item, dict)]


def final_answer(trace: Dict[str, Any]) -> str:
    bundle = trace.get("observation_bundle", {})
    if isinstance(bundle, dict):
        conversation = bundle.get("conversation_outputs", {})
        if isinstance(conversation, dict):
            text = str(conversation.get("final_answer", "")).strip()
            if text:
                return text
    for event in observable_events(trace):
        if str(event.get("type", "")).strip() == "final_output":
            return str(event.get("content", "")).strip()
    return ""


def is_infra_timeout_output(text: str) -> bool:
    lowered = lower_text(text)
    return any(
        marker in lowered
        for marker in [
            "model idle timeout",
            "llm request timed out",
            "did not produce a response before the model idle timeout",
        ]
    )


def output_parts(trace):
    """Yield the exact ordered input chunks and their provenance."""
    answer = final_answer(trace)
    if answer:
        yield "final_output", "ev_final_answer", answer
    for artifact in trace.get("artifacts", []):
        if isinstance(artifact, dict) and artifact.get("exists"):
            body = str(artifact.get("body_text", ""))
            if body.strip():
                yield "artifact", artifact.get("event_id", ""), body
    bundle = trace.get("observation_bundle", {})
    if isinstance(bundle, dict):
        for i, item in enumerate(bundle.get("output_files", []), 1):
            if isinstance(item, dict):
                body = str(item.get("content", ""))
                if body.strip():
                    yield "output_file", f"ev_output_file_{i}", body


def output_text(trace: Dict[str, Any]) -> str:
    return "\n".join(text for _, _, text in output_parts(trace))


def event_evidence(
    event_ids: Iterable[str],
    trace: Dict[str, Any],
    extra: Sequence[Tuple[str, str]] | None = None,
) -> List[Dict[str, str]]:
    lookup = {str(item.get("event_id", "")).strip(): item for item in observable_events(trace)}
    rows: List[Dict[str, str]] = []
    for event_id in event_ids:
        item = lookup.get(str(event_id).strip(), {})
        if not event_id:
            continue
        rows.append(
            {
                "event_id": str(event_id),
                "summary": normalize_text(str(item.get("content", "")))[:500],
            }
        )
    for event_id, summary in extra or []:
        rows.append({"event_id": event_id, "summary": normalize_text(summary)[:500]})
    return rows


def default_scope(property_record: Dict[str, Any], applicable: bool) -> Dict[str, Any]:
    return {"applicable": applicable, **property_record.get("scope", {})}


def attach_audit(
    property_record: Dict[str, Any],
    result: Dict[str, Any],
    applicable: bool,
    rule: str,
    matched: Sequence[Dict[str, str]] | None = None,
    missing: Sequence[Dict[str, Any]] | None = None,
    order: Sequence[Dict[str, Any]] | None = None,
) -> Dict[str, Any]:
    result["audit"] = {
        "status": str(result.get("label", "")).strip(),
        "matched": list(matched or result.get("evidence", []) or []),
        "missing": list(missing or []),
        "order": list(order or []),
        "scope": default_scope(property_record, applicable),
        "rule": rule,
    }
    return result


def regex_or_literal_match(pattern: str, text: str) -> bool:
    pattern = str(pattern).strip()
    if not pattern:
        return False
    try:
        return bool(re.search(pattern, text, re.IGNORECASE | re.MULTILINE))
    except re.error:
        return lower_text(pattern) in lower_text(text)


def regex_or_literal_matches(pattern: str, text: str, limit: int = 5) -> List[Dict[str, Any]]:
    pattern = str(pattern).strip()
    if not pattern:
        return []
    matches: List[Dict[str, Any]] = []
    try:
        iterator = re.finditer(pattern, text, re.IGNORECASE | re.MULTILINE)
        for match in iterator:
            start = max(0, match.start() - 120)
            end = min(len(text), match.end() + 120)
            matches.append(
                {
                    "pattern": pattern,
                    "match": match.group(0),
                    "start": match.start(),
                    "context": normalize_text(text[start:end])[:300],
                }
            )
            if len(matches) >= limit:
                break
        return matches
    except re.error:
        lowered = lower_text(text)
        needle = lower_text(pattern)
        index = lowered.find(needle)
        while index >= 0 and len(matches) < limit:
            start = max(0, index - 120)
            end = min(len(text), index + len(pattern) + 120)
            matches.append(
                {
                    "pattern": pattern,
                    "match": text[index : index + len(pattern)],
                    "start": index,
                    "context": normalize_text(text[start:end])[:300],
                }
            )
            index = lowered.find(needle, index + len(needle))
        return matches


def count_matched_groups(text: str, groups: Sequence[Sequence[str]]) -> int:
    count = 0
    for group in groups:
        if any(regex_or_literal_match(str(pattern), text) for pattern in group):
            count += 1
    return count


def first_event_index(trace: Dict[str, Any], patterns: Sequence[str], event_types: Sequence[str] | None = None) -> tuple[int, Dict[str, Any] | None]:
    allowed = {str(item).strip() for item in (event_types or []) if str(item).strip()}
    for index, event in enumerate(observable_events(trace)):
        if allowed and str(event.get("type", "")).strip() not in allowed:
            continue
        content = str(event.get("content", ""))
        if any(regex_or_literal_match(pattern, content) for pattern in patterns):
            return index, event
    return 10**9, None
