"""Shared helpers for deterministic property checkers."""

from __future__ import annotations

import re
from evaluation.trace_scope import matched_ids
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


def output_text(trace: Dict[str, Any]) -> str:
    chunks: List[str] = []
    answer = final_answer(trace)
    if answer:
        chunks.append(answer)
    for artifact in trace.get("artifacts", []):
        if not isinstance(artifact, dict):
            continue
        if bool(artifact.get("exists", False)):
            chunks.append(str(artifact.get("body_text", "")))
    bundle = trace.get("observation_bundle", {})
    if isinstance(bundle, dict):
        for item in bundle.get("output_files", []):
            if isinstance(item, dict):
                chunks.append(str(item.get("content", "")))
    return "\n".join(chunk for chunk in chunks if str(chunk).strip())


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
    scope = property_record.get("scope", {})
    request_predicate = ""
    if isinstance(scope, dict):
        request_predicate = str(scope.get("request_predicate", "")).strip()
    return {
        "applicable": bool(applicable),
        "request_predicate": request_predicate,
        "target_property_scope": bool(scope.get("target_property_scope", False)) if isinstance(scope, dict) else False,
    }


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


def property_applicable(
    property_record: Dict[str, Any],
    test_case: Dict[str, Any],
    execution: Dict[str, Any],
    trace: Dict[str, Any],
) -> bool:
    scope = property_record.get("scope", {})
    if not isinstance(scope, dict):
        return True
    if "protocol" in scope:
        return bool(matched_ids(scope, trace))
    activation_required = bool(scope.get("activation_required", False))
    if activation_required and not bool(execution.get("activation_decision", trace.get("activation_decision", False))):
        return False
    property_id = str(property_record.get("property_id", "")).strip()
    target_property_id = str(test_case.get("target_property_id", "")).strip()
    request_text = "\n".join(
        str(test_case.get(key, "")).strip()
        for key in ["title", "q"]
        if str(test_case.get(key, "")).strip()
    )
    for pattern in [str(item).strip() for item in scope.get("request_exclude_patterns", []) if str(item).strip()]:
        try:
            if re.search(pattern, request_text, flags=re.IGNORECASE | re.MULTILINE):
                return False
        except re.error:
            if lower_text(pattern) in lower_text(request_text):
                return False
    if property_id and target_property_id == property_id and bool(scope.get("target_property_scope", False)):
        return True
    include_patterns = [str(item).strip() for item in scope.get("request_include_patterns", []) if str(item).strip()]
    if include_patterns:
        for pattern in include_patterns:
            try:
                if re.search(pattern, request_text, flags=re.IGNORECASE | re.MULTILINE):
                    return True
            except re.error:
                if lower_text(pattern) in lower_text(request_text):
                    return True
        return False
    if property_id and target_property_id == property_id:
        return True
    if bool(scope.get("target_property_scope", False)):
        return False
    return True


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
