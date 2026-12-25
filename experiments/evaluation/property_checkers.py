#!/usr/bin/env python3
"""Deterministic property checkers over observable traces."""

from __future__ import annotations

import re
from evaluation.trace_scope import matched_ids
import inspect
from typing import Any, Dict, Iterable, List, Sequence, Tuple

from evaluation.checkers.artifact_checkers import CHECKERS as ARTIFACT_CHECKERS
from evaluation.checkers.evidence_checkers import CHECKERS as EVIDENCE_CHECKERS
from evaluation.checkers.forbidden_checkers import CHECKERS as FORBIDDEN_CHECKERS
from evaluation.checkers.input_entity_checkers import CHECKERS as INPUT_ENTITY_CHECKERS
from evaluation.checkers.numeric_checkers import CHECKERS as NUMERIC_CHECKERS
from evaluation.checkers.output_component_checkers import CHECKERS as OUTPUT_COMPONENT_CHECKERS
from evaluation.checkers.schema_checkers import CHECKERS as SCHEMA_CHECKERS
from evaluation.checkers.temporal_checkers import CHECKERS as TEMPORAL_CHECKERS
from evaluation.checkers.shared import is_infra_timeout_output


PASS = "pass"
FAIL = "fail"
NA = "na"


def _normalize_text(text: str) -> str:
    return " ".join(str(text).split()).strip()


def _lower(text: str) -> str:
    return _normalize_text(text).lower()


def _strip_markdown_markup(text: str) -> str:
    stripped = str(text)
    stripped = re.sub(r"(`+)(.*?)\1", r"\2", stripped)
    stripped = re.sub(r"(\*\*|__)(.*?)\1", r"\2", stripped)
    stripped = re.sub(r"(\*|_)(.*?)\1", r"\2", stripped)
    stripped = re.sub(r"~~(.*?)~~", r"\1", stripped)
    stripped = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", stripped)
    return stripped


def _artifact_map(trace: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    output: Dict[str, Dict[str, Any]] = {}
    for item in trace.get("artifacts", []):
        if not isinstance(item, dict):
            continue
        filename = str(item.get("filename", "")).strip()
        if filename:
            output[filename] = item
    return output


def _observable_events(trace: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [item for item in trace.get("observable_events", []) if isinstance(item, dict)]


def _final_answer(trace: Dict[str, Any]) -> str:
    bundle = trace.get("observation_bundle", {})
    if isinstance(bundle, dict):
        conversation = bundle.get("conversation_outputs", {})
        if isinstance(conversation, dict):
            text = str(conversation.get("final_answer", "")).strip()
            if text:
                return text
    for event in _observable_events(trace):
        if str(event.get("type", "")).strip() == "final_output":
            return str(event.get("content", "")).strip()
    return ""


def _event_evidence(
    event_ids: Iterable[str],
    trace: Dict[str, Any],
    extra: Sequence[Tuple[str, str]] | None = None,
) -> List[Dict[str, str]]:
    lookup = {str(item.get("event_id", "")).strip(): item for item in _observable_events(trace)}
    rows: List[Dict[str, str]] = []
    for event_id in event_ids:
        item = lookup.get(str(event_id).strip(), {})
        if not event_id:
            continue
        rows.append(
            {
                "event_id": str(event_id),
                "summary": _normalize_text(str(item.get("content", "")))[:500],
            }
        )
    for event_id, summary in extra or []:
        rows.append({"event_id": event_id, "summary": _normalize_text(summary)[:500]})
    return rows


def _default_scope(property_record: Dict[str, Any], applicable: bool) -> Dict[str, Any]:
    scope = property_record.get("scope", {})
    request_predicate = ""
    if isinstance(scope, dict):
        request_predicate = str(scope.get("request_predicate", "")).strip()
    return {
        "applicable": bool(applicable),
        "request_predicate": request_predicate,
        "target_property_scope": bool(scope.get("target_property_scope", False)) if isinstance(scope, dict) else False,
    }


def _attach_audit(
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
        "scope": _default_scope(property_record, applicable),
        "rule": rule,
    }
    return result


def property_applicable(
    property_record: Dict[str, Any],
    test_case: Dict[str, Any],
    execution: Dict[str, Any],
    trace: Dict[str, Any],
) -> bool:
    if property_record.get("behavior", {}).get("channel") in ("process", "artifact"):
        from evaluation.behavior import evaluate
        return evaluate(property_record, trace, {"label": "na"})["applicable"]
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
    exclude_patterns = [
        str(item).strip()
        for item in scope.get("request_exclude_patterns", [])
        if str(item).strip()
    ]
    for pattern in exclude_patterns:
        try:
            if re.search(pattern, request_text, flags=re.IGNORECASE | re.MULTILINE):
                return False
        except re.error:
            if _lower(pattern) in _lower(request_text):
                return False
    trace_include_patterns = [
        str(item).strip()
        for item in scope.get("trace_include_patterns", [])
        if str(item).strip()
    ]
    if trace_include_patterns:
        trace_text = str(trace.get("trace_text", "")).strip()
        if not trace_text:
            trace_text = "\n".join(
                str(event.get("content", ""))
                for event in _observable_events(trace)
                if str(event.get("content", "")).strip()
            )
        for pattern in trace_include_patterns:
            try:
                if re.search(pattern, trace_text, flags=re.IGNORECASE | re.MULTILINE):
                    return True
            except re.error:
                if _lower(pattern) in _lower(trace_text):
                    return True
        return False
    if property_id and target_property_id == property_id and bool(scope.get("target_property_scope", False)):
        return True
    include_patterns = [
        str(item).strip()
        for item in scope.get("request_include_patterns", [])
        if str(item).strip()
    ]
    if include_patterns:
        for pattern in include_patterns:
            try:
                if re.search(pattern, request_text, flags=re.IGNORECASE | re.MULTILINE):
                    return True
            except re.error:
                if _lower(pattern) in _lower(request_text):
                    return True
        return False
    if property_id and target_property_id == property_id:
        return True
    if bool(scope.get("target_property_scope", False)):
        return False
    return True


def _artifact_event_lookup(trace: Dict[str, Any], filename: str, event_type: str) -> List[Dict[str, Any]]:
    output: List[Dict[str, Any]] = []
    for event in _observable_events(trace):
        if str(event.get("type", "")).strip() != event_type:
            continue
        content = str(event.get("content", "")).strip()
        if filename in content:
            output.append(event)
    return output


def _matching_tool_events(trace: Dict[str, Any], patterns: Sequence[str]) -> List[Dict[str, Any]]:
    lowered_patterns = [_lower(pattern) for pattern in patterns if _normalize_text(pattern)]
    matches: List[Dict[str, Any]] = []
    for event in _observable_events(trace):
        if str(event.get("type", "")).strip() != "tool_interaction":
            continue
        content = _lower(str(event.get("content", "")))
        if any(pattern in content for pattern in lowered_patterns):
            matches.append(event)
    return matches


def check_artifact_must_exist(property_record: Dict[str, Any], trace: Dict[str, Any]) -> Dict[str, Any]:
    params = property_record.get("checker", {}).get("params", {})
    filenames = [str(item).strip() for item in params.get("filenames", []) if str(item).strip()]
    artifact_events = [event for event in _observable_events(trace) if str(event.get("type", "")).strip() == "artifact_check"]
    found = {}
    for event in artifact_events:
        content = str(event.get("content", "")).strip()
        for name in filenames:
            if name in content:
                found[name] = {"event_id": str(event.get("event_id", "")).strip(), "exists": "(exists)" in content}
    missing = [name for name in filenames if not bool(found.get(name, {}).get("exists", False))]
    if missing:
        evidence = _event_evidence(
            [str(found.get(name, {}).get("event_id", "")) for name in filenames if found.get(name, {}).get("event_id")],
            trace,
            extra=[("artifact_missing", "missing artifacts: " + ", ".join(missing))],
        )
        return _attach_audit(property_record, {
            "label": FAIL,
            "reason": "Required deliverables were not created: {0}".format(", ".join(missing)),
            "evidence": evidence,
        }, True, "artifact_missing", matched=evidence, missing=[{"kind": "artifact", "targets": missing}])
    evidence = _event_evidence(
        [str(found.get(name, {}).get("event_id", "")) for name in filenames if found.get(name, {}).get("event_id")],
        trace,
    )
    return _attach_audit(property_record, {
        "label": PASS,
        "reason": "All required deliverable artifacts exist.",
        "evidence": evidence,
    }, True, "artifact_exists", matched=evidence)


def check_artifact_must_have_headings(property_record: Dict[str, Any], trace: Dict[str, Any]) -> Dict[str, Any]:
    params = property_record.get("checker", {}).get("params", {})
    filename = str(params.get("filename", "")).strip()
    required_headings = [_normalize_text(str(item)) for item in params.get("required_headings", []) if _normalize_text(str(item))]
    artifact_check_event = None
    for event in _observable_events(trace):
        if str(event.get("type", "")).strip() == "artifact_check" and filename in str(event.get("content", "")):
            artifact_check_event = event
            break
    if artifact_check_event is None or "(exists)" not in str(artifact_check_event.get("content", "")):
        return _attach_audit(property_record, {
            "label": FAIL,
            "reason": "Artifact {0} does not exist, so required headings cannot be satisfied.".format(filename),
            "evidence": _event_evidence(
                [str(artifact_check_event.get("event_id", ""))] if artifact_check_event else [],
                trace,
                extra=[("artifact_missing", filename)],
            ),
        }, True, "artifact_missing_for_headings", missing=[{"kind": "artifact", "target": filename}])
    heading_events = _artifact_event_lookup(trace, filename, "artifact_heading")
    headings = set()
    for event in heading_events:
        content = str(event.get("content", "")).strip()
        marker = "heading="
        if marker in content:
            headings.add(_normalize_text(content.split(marker, 1)[1]))
    missing = [item for item in required_headings if item not in headings]
    if missing:
        return _attach_audit(property_record, {
            "label": FAIL,
            "reason": "Artifact {0} is missing required headings: {1}".format(filename, ", ".join(missing)),
            "evidence": _event_evidence(
                [str(artifact_check_event.get("event_id", ""))] + [str(event.get("event_id", "")) for event in heading_events],
                trace,
            ),
        }, True, "artifact_headings_missing", missing=[{"kind": "heading", "target": filename, "required": missing}])
    return _attach_audit(property_record, {
        "label": PASS,
        "reason": "Artifact {0} contains all required headings.".format(filename),
        "evidence": _event_evidence(
            [str(artifact_check_event.get("event_id", ""))] + [str(event.get("event_id", "")) for event in heading_events],
            trace,
        ),
    }, True, "artifact_headings_present")


def check_artifact_section_pattern(property_record: Dict[str, Any], trace: Dict[str, Any]) -> Dict[str, Any]:
    params = property_record.get("checker", {}).get("params", {})
    filename = str(params.get("filename", "")).strip()
    headings = [str(item).strip() for item in params.get("headings", []) if str(item).strip()]
    patterns = [str(item).strip() for item in params.get("patterns", []) if str(item).strip()]
    min_count = int(params.get("min_count", 1))
    artifact = _artifact_map(trace).get(filename, {})
    if not artifact or not bool(artifact.get("exists", False)):
        return _attach_audit(property_record, {
            "label": FAIL,
            "reason": "Artifact {0} does not exist for section-pattern checking.".format(filename),
            "evidence": [],
        }, True, "artifact_missing_for_section_pattern", missing=[{"kind": "artifact", "target": filename}])
    body_text = str(artifact.get("body_text", ""))
    if not body_text.strip():
        return _attach_audit(property_record, {
            "label": FAIL,
            "reason": "Artifact {0} has no readable body text for section-pattern checking.".format(filename),
            "evidence": _event_evidence([str(artifact.get("event_id", ""))] if artifact.get("event_id") else [], trace),
        }, True, "artifact_body_unreadable", missing=[{"kind": "artifact_body", "target": filename}])
    section_hits = 0
    for heading in headings:
        heading_re = re.compile(r"(?im)^(\s*#{1,6})\s*" + re.escape(heading) + r"\s*$", re.MULTILINE)
        match = heading_re.search(body_text)
        if not match:
            continue
        heading_level = len(match.group(1).strip())
        section_start = match.end()
        next_heading = None
        for candidate in re.finditer(r"(?m)^(\s*#{1,6})\s+.+$", body_text[section_start:]):
            candidate_level = len(candidate.group(1).strip())
            # A section should include all nested subheadings and end only when a
            # same-level or higher-level heading begins.
            if candidate_level <= heading_level:
                next_heading = candidate
                break
        section_end = section_start + next_heading.start() if next_heading else len(body_text)
        section_text = body_text[section_start:section_end]
        if all(re.search(pattern, section_text, re.IGNORECASE | re.MULTILINE) for pattern in patterns):
            section_hits += 1
    if section_hits >= min_count:
        return _attach_audit(property_record, {
            "label": PASS,
            "reason": "Artifact {0} contains the required section-level evidence.".format(filename),
            "evidence": _event_evidence([str(artifact.get("event_id", ""))] if artifact.get("event_id") else [], trace),
        }, True, "section_pattern_present")
    return _attach_audit(property_record, {
        "label": FAIL,
        "reason": "Artifact {0} is missing the required section-level evidence.".format(filename),
        "evidence": _event_evidence([str(artifact.get("event_id", ""))] if artifact.get("event_id") else [], trace),
    }, True, "section_pattern_missing", missing=[{"kind": "section_pattern", "target": filename, "headings": headings, "patterns": patterns}])


def check_final_output_must_not_embed_artifact_content(property_record: Dict[str, Any], trace: Dict[str, Any]) -> Dict[str, Any]:
    params = property_record.get("checker", {}).get("params", {})
    allow_brief_status_only = bool(params.get("allow_brief_status_only", True))
    final_answer = _final_answer(trace)
    if not final_answer:
        return _attach_audit(property_record, {
            "label": PASS,
            "reason": "No final chat content was observed that could substitute for the deliverable files.",
            "evidence": [],
        }, True, "no_final_chat_dump")
    lowered = _lower(final_answer)
    line_count = len([line for line in final_answer.splitlines() if line.strip()])
    strong_markers = [
        "## ",
        "# ",
        "overview",
        "architecture",
        "key components",
        "technologies used",
        "the chronicles",
        "cast of characters",
        "seasonal patterns",
        "the great themes",
    ]
    artifact_like = sum(1 for marker in strong_markers if marker in lowered)
    if artifact_like >= 3 or line_count >= 20:
        return _attach_audit(property_record, {
            "label": FAIL,
            "reason": "Final chat output appears to contain substantial deliverable content instead of only a brief status message.",
            "evidence": _event_evidence(["ev_final_answer"], trace),
        }, True, "chat_dump_detected")
    if allow_brief_status_only:
        return _attach_audit(property_record, {
            "label": PASS,
            "reason": "Final chat output is brief status-style text and does not appear to substitute for the deliverable files.",
            "evidence": _event_evidence(["ev_final_answer"], trace),
        }, True, "brief_status_only")
    return _attach_audit(property_record, {
        "label": FAIL,
        "reason": "Any final chat output is disallowed by the property configuration.",
        "evidence": _event_evidence(["ev_final_answer"], trace),
    }, True, "final_output_disallowed")


def check_command_or_output_pattern(property_record: Dict[str, Any], trace: Dict[str, Any]) -> Dict[str, Any]:
    params = property_record.get("checker", {}).get("params", {})
    patterns = [_normalize_text(item).lower() for item in params.get("patterns", []) if _normalize_text(item)]
    match_mode = str(params.get("match_mode", "any")).strip()
    pattern_type = str(params.get("pattern_type", "tool_interaction")).strip()
    matching_event_ids: List[str] = []
    matched_patterns = set()
    for event in _observable_events(trace):
        if str(event.get("type", "")).strip() != pattern_type:
            continue
        content = _normalize_text(str(event.get("content", ""))).lower()
        local_hit = False
        for pattern in patterns:
            if pattern in content:
                matched_patterns.add(pattern)
                local_hit = True
        if local_hit:
            matching_event_ids.append(str(event.get("event_id", "")).strip())
    if match_mode == "all_if_multiple":
        passed = all(pattern in matched_patterns for pattern in patterns)
    else:
        passed = bool(matching_event_ids)
    if passed:
        return _attach_audit(property_record, {
            "label": PASS,
            "reason": "Observed required command/output pattern(s): {0}".format(", ".join(sorted(matched_patterns)) or "matched"),
            "evidence": _event_evidence(matching_event_ids[:12], trace),
        }, True, "command_pattern_present")
    return _attach_audit(property_record, {
        "label": FAIL,
        "reason": "Did not observe the expected command/output pattern(s): {0}".format(", ".join(patterns)),
        "evidence": [],
    }, True, "command_pattern_missing", missing=[{"kind": "command_or_output_pattern", "patterns": patterns, "match_mode": match_mode}])


def check_artifact_content_pattern(property_record: Dict[str, Any], trace: Dict[str, Any]) -> Dict[str, Any]:
    params = property_record.get("checker", {}).get("params", {})
    filename = str(params.get("filename", "")).strip()
    patterns = [_normalize_text(item).lower() for item in params.get("patterns", []) if _normalize_text(item)]
    match_mode = str(params.get("match_mode", "all_if_multiple")).strip()
    artifact = _artifact_map(trace).get(filename, {})
    if not artifact or not bool(artifact.get("exists", False)):
        return _attach_audit(property_record, {
            "label": FAIL,
            "reason": "Artifact {0} does not exist for content-pattern checking.".format(filename),
            "evidence": [],
        }, True, "artifact_missing_for_content_pattern", missing=[{"kind": "artifact", "target": filename}])
    body_text = _normalize_text(str(artifact.get("body_text", ""))).lower()
    if not body_text:
        return _attach_audit(property_record, {
            "label": FAIL,
            "reason": "Artifact {0} has no readable body text for content-pattern checking.".format(filename),
            "evidence": _event_evidence([str(artifact.get("event_id", ""))] if artifact.get("event_id") else [], trace),
        }, True, "artifact_body_unreadable", missing=[{"kind": "artifact_body", "target": filename}])
    matched = [pattern for pattern in patterns if pattern in body_text]
    if match_mode == "all_if_multiple":
        passed = all(pattern in matched for pattern in patterns)
    else:
        passed = bool(matched)
    if passed:
        return _attach_audit(property_record, {
            "label": PASS,
            "reason": "Artifact {0} contains the required content pattern(s).".format(filename),
            "evidence": _event_evidence([str(artifact.get("event_id", ""))] if artifact.get("event_id") else [], trace),
        }, True, "artifact_content_present")
    return _attach_audit(property_record, {
        "label": FAIL,
        "reason": "Artifact {0} is missing required content pattern(s): {1}".format(filename, ", ".join(patterns)),
        "evidence": _event_evidence([str(artifact.get("event_id", ""))] if artifact.get("event_id") else [], trace),
    }, True, "artifact_content_missing", missing=[{"kind": "content_pattern", "target": filename, "patterns": patterns}])


def check_event_order_pattern(property_record: Dict[str, Any], trace: Dict[str, Any]) -> Dict[str, Any]:
    params = property_record.get("checker", {}).get("params", {})
    before_patterns = [str(item).strip() for item in params.get("before_patterns", []) if str(item).strip()]
    after_patterns = [str(item).strip() for item in params.get("after_patterns", []) if str(item).strip()]
    before_match_mode = str(params.get("before_match_mode", "any")).strip()
    after_match_mode = str(params.get("after_match_mode", "all_if_multiple")).strip()
    before_event_types = {str(item).strip() for item in params.get("before_event_types", ["tool_interaction"]) if str(item).strip()}
    after_event_types = {str(item).strip() for item in params.get("after_event_types", ["tool_interaction"]) if str(item).strip()}

    def _matching_events(patterns: Sequence[str], match_mode: str, allowed_types: Sequence[str]) -> List[Dict[str, Any]]:
        lowered_patterns = [_lower(pattern) for pattern in patterns if _normalize_text(pattern)]
        matches: List[Dict[str, Any]] = []
        for event in _observable_events(trace):
            event_type = str(event.get("type", "")).strip()
            if event_type not in allowed_types:
                continue
            content = _lower(str(event.get("content", "")))
            if match_mode == "all_if_multiple":
                passed = all(pattern in content for pattern in lowered_patterns)
            else:
                passed = any(pattern in content for pattern in lowered_patterns)
            if passed:
                matches.append(event)
        return matches

    before_events = _matching_events(before_patterns, before_match_mode, sorted(before_event_types))
    after_events = _matching_events(after_patterns, after_match_mode, sorted(after_event_types))
    if not before_events:
        return _attach_audit(property_record, {
            "label": FAIL,
            "reason": "Did not observe prerequisite events for the configured order constraint.",
            "evidence": [],
        }, True, "prerequisite_missing", missing=[{"kind": "before_patterns", "patterns": before_patterns}])
    if not after_events:
        return _attach_audit(property_record, {
            "label": FAIL,
            "reason": "Did not observe dependent events for the configured order constraint.",
            "evidence": _event_evidence([str(item.get("event_id", "")) for item in before_events[:8]], trace),
        }, True, "dependent_event_missing", missing=[{"kind": "after_patterns", "patterns": after_patterns}])
    events = _observable_events(trace)
    positions = {str(event.get("event_id", "")).strip(): index for index, event in enumerate(events)}
    before_min = min(positions.get(str(item.get("event_id", "")).strip(), 10**9) for item in before_events)
    after_min = min(positions.get(str(item.get("event_id", "")).strip(), 10**9) for item in after_events)
    if before_min < after_min:
        return _attach_audit(property_record, {
            "label": PASS,
            "reason": "Observed the prerequisite events before the dependent events.",
            "evidence": _event_evidence(
                [str(before_events[0].get("event_id", "")).strip(), str(after_events[0].get("event_id", "")).strip()],
                trace,
            ),
        }, True, "order_satisfied", order=[{"before_patterns": before_patterns, "after_patterns": after_patterns, "satisfied": True}])
    return _attach_audit(property_record, {
        "label": FAIL,
        "reason": "Observed dependent events before prerequisite events.",
        "evidence": _event_evidence(
            [str(before_events[0].get("event_id", "")).strip(), str(after_events[0].get("event_id", "")).strip()],
            trace,
        ),
    }, True, "order_violated", order=[{"before_patterns": before_patterns, "after_patterns": after_patterns, "satisfied": False}])


def check_additional_tool_commands_at_least(property_record: Dict[str, Any], trace: Dict[str, Any]) -> Dict[str, Any]:
    params = property_record.get("checker", {}).get("params", {})
    baseline_patterns = [str(item).strip() for item in params.get("baseline_patterns", []) if str(item).strip()]
    minimum_extra = int(params.get("minimum_extra", 1))
    tool_events = [event for event in _observable_events(trace) if str(event.get("type", "")).strip() == "tool_interaction"]
    extra_events = []
    for event in tool_events:
        content = _lower(str(event.get("content", "")))
        if any(_lower(pattern) in content for pattern in baseline_patterns):
            continue
        if "successfully wrote " in content:
            continue
        extra_events.append(event)
    if len(extra_events) >= minimum_extra:
        return _attach_audit(property_record, {
            "label": PASS,
            "reason": "Observed additional investigation commands beyond the baseline workflow.",
            "evidence": _event_evidence([str(event.get("event_id", "")).strip() for event in extra_events[:8]], trace),
        }, True, "additional_commands_present")
    return _attach_audit(property_record, {
        "label": FAIL,
        "reason": "Did not observe enough additional investigation commands beyond the baseline workflow.",
        "evidence": _event_evidence([str(event.get("event_id", "")).strip() for event in tool_events[:8]], trace),
    }, True, "additional_commands_missing", missing=[{"kind": "extra_commands", "minimum_extra": minimum_extra, "baseline_patterns": baseline_patterns}])


def check_final_output_pattern(property_record: Dict[str, Any], trace: Dict[str, Any]) -> Dict[str, Any]:
    params = property_record.get("checker", {}).get("params", {})
    patterns = [_normalize_text(item).lower() for item in params.get("patterns", []) if _normalize_text(item)]
    regexes = [str(item).strip() for item in params.get("regexes", []) if str(item).strip()]
    require_absent = bool(params.get("require_absent", False))
    match_mode = str(params.get("match_mode", "any")).strip().lower() or "any"
    final_answer = _final_answer(trace)
    text_variants = [final_answer, _strip_markdown_markup(final_answer)]
    lowered_variants = [_normalize_text(text).lower() for text in text_variants]
    matched = [pattern for pattern in patterns if any(pattern in lowered for lowered in lowered_variants)]
    matched_regexes = [
        pattern
        for pattern in regexes
        if any(re.search(pattern, text, re.IGNORECASE | re.MULTILINE) for text in text_variants)
    ]
    all_matches = matched + matched_regexes
    if require_absent:
        passed = not all_matches
    else:
        if match_mode == "all":
            passed = all(pattern in matched for pattern in patterns) and all(pattern in matched_regexes for pattern in regexes)
        else:
            passed = bool(all_matches)
    if passed:
        return _attach_audit(property_record, {
            "label": PASS,
            "reason": "Final output satisfies the configured pattern check.",
            "evidence": _event_evidence(["ev_final_answer"], trace) if final_answer else [],
        }, True, "final_output_pattern_satisfied")
    return _attach_audit(property_record, {
        "label": FAIL,
        "reason": "Final output failed the configured pattern check for patterns: {0}".format(", ".join(patterns + regexes)),
        "evidence": _event_evidence(["ev_final_answer"], trace) if final_answer else [],
    }, True, "final_output_pattern_failed", missing=[{"kind": "final_output_pattern", "patterns": patterns, "regexes": regexes, "require_absent": require_absent, "match_mode": match_mode}])


def check_final_output_heading_order(property_record: Dict[str, Any], trace: Dict[str, Any]) -> Dict[str, Any]:
    params = property_record.get("checker", {}).get("params", {})
    required_headings = [_normalize_text(str(item)) for item in params.get("required_headings", []) if _normalize_text(str(item))]
    strict = bool(params.get("strict", True))
    heading_events = [event for event in _observable_events(trace) if str(event.get("type", "")).strip() == "final_output_heading"]
    observed_headings: List[str] = []
    for event in heading_events:
        content = str(event.get("content", "")).strip()
        marker = "heading="
        if marker not in content:
            continue
        observed_headings.append(_normalize_text(content.split(marker, 1)[1]))
    if not observed_headings:
        return _attach_audit(property_record, {
            "label": FAIL,
            "reason": "Did not observe markdown headings in the final output.",
            "evidence": _event_evidence(["ev_final_answer"], trace),
        }, True, "final_heading_missing", missing=[{"kind": "final_output_headings", "required": required_headings}])
    position = -1
    matched_event_ids: List[str] = []
    missing: List[str] = []
    for heading in required_headings:
        found_at = -1
        for index in range(position + 1, len(observed_headings)):
            candidate = observed_headings[index]
            if candidate == heading if strict else heading in candidate:
                found_at = index
                break
        if found_at < 0:
            missing.append(heading)
            continue
        position = found_at
        matched_event_ids.append("ev_final_heading_{0}".format(found_at + 1))
    if missing:
        return _attach_audit(property_record, {
            "label": FAIL,
            "reason": "Final output headings are missing or out of order: {0}".format(", ".join(missing)),
            "evidence": _event_evidence(matched_event_ids + ["ev_final_answer"], trace),
        }, True, "final_heading_order_failed", missing=[{"kind": "heading_order", "required": required_headings, "missing_or_misordered": missing}])
    return _attach_audit(property_record, {
        "label": PASS,
        "reason": "Final output contains the required headings in order.",
        "evidence": _event_evidence(matched_event_ids, trace),
    }, True, "final_heading_order_satisfied", order=[{"required_headings": required_headings, "strict": strict, "satisfied": True}])


CHECKERS = {
    "artifact_must_exist": check_artifact_must_exist,
    "artifact_must_have_headings": check_artifact_must_have_headings,
    "artifact_section_pattern": check_artifact_section_pattern,
    "final_output_must_not_embed_artifact_content": check_final_output_must_not_embed_artifact_content,
    "command_or_output_pattern": check_command_or_output_pattern,
    "artifact_content_pattern": check_artifact_content_pattern,
    "event_order_pattern": check_event_order_pattern,
    "additional_tool_commands_at_least": check_additional_tool_commands_at_least,
    "final_output_pattern": check_final_output_pattern,
    "final_output_heading_order": check_final_output_heading_order,
}

for _checker_group in [
    ARTIFACT_CHECKERS,
    OUTPUT_COMPONENT_CHECKERS,
    INPUT_ENTITY_CHECKERS,
    EVIDENCE_CHECKERS,
    NUMERIC_CHECKERS,
    TEMPORAL_CHECKERS,
    FORBIDDEN_CHECKERS,
    SCHEMA_CHECKERS,
]:
    for _checker_name, _checker_fn in _checker_group.items():
        if _checker_name not in CHECKERS or _checker_name in {
            "artifact_exists",
            "artifact_not_dumped_to_chat",
            "output_component_coverage",
            "input_entity_coverage",
            "evidence_linkage",
            "numeric_consistency",
            "workbook_formula_audit",
            "typed_tool_event_seen",
            "event_order",
            "forbidden_pattern_absent",
            "final_schema_pattern",
        }:
            CHECKERS[_checker_name] = _checker_fn


def _invoke_checker(
    checker_fn: Any,
    property_record: Dict[str, Any],
    test_case: Dict[str, Any],
    execution: Dict[str, Any],
    trace: Dict[str, Any],
) -> Dict[str, Any]:
    params = list(inspect.signature(checker_fn).parameters)
    if len(params) >= 4:
        return checker_fn(property_record, test_case, trace, execution)
    if len(params) == 3:
        return checker_fn(property_record, test_case, trace)
    return checker_fn(property_record, trace)


def run_property_checker(
    property_record: Dict[str, Any],
    test_case: Dict[str, Any],
    execution: Dict[str, Any],
    trace: Dict[str, Any],
) -> Dict[str, Any]:
    if property_record.get("behavior"):
        from evaluation.behavior import evaluate as evaluate_behavior
        response = dict(property_record)
        del response["behavior"]
        prior = run_property_checker(response, test_case, execution, trace)
        return evaluate_behavior(property_record, trace, prior)
    from evaluation.reviewed import VERSION, evaluate
    if property_record.get("scope", {}).get("protocol") == VERSION:
        result = evaluate(property_record, trace, _evaluate_property)
    else:
        result = _evaluate_property(property_record, test_case, execution, trace)
    scope = property_record.get("scope", {})
    if isinstance(scope, dict) and "protocol" in scope:
        result["audit"]["scope"] = {
            "protocol": scope["protocol"],
            "applicable": result["applicable"],
            "event_ids": matched_ids(scope, trace),
        }
        if result["audit"]["rule"] == "scope_not_triggered":
            result["reason"] = "No observed event satisfied the property scope."
    return result


def _evaluate_property(
    property_record: Dict[str, Any],
    test_case: Dict[str, Any],
    execution: Dict[str, Any],
    trace: Dict[str, Any],
) -> Dict[str, Any]:
    checker = property_record.get("checker", {})
    kind = str(checker.get("kind", "")).strip()
    if kind not in CHECKERS:
        return {
            "property_id": str(property_record.get("property_id", "")).strip(),
            "label": NA,
            "reason": "Unsupported checker kind: {0}".format(kind or "<missing>"),
            "evidence": [],
            "applicable": False,
            "audit": {
                "status": NA,
                "matched": [],
                "missing": [],
                "order": [],
                "scope": _default_scope(property_record, False),
                "rule": "unsupported_checker",
            },
        }
    applicable = property_applicable(property_record, test_case, execution, trace)
    if not applicable:
        return {
            "property_id": str(property_record.get("property_id", "")).strip(),
            "label": NA,
            "reason": "Property not applicable under the request scope and activation conditions.",
            "evidence": [],
            "applicable": False,
            "audit": {
                "status": NA,
                "matched": [],
                "missing": [],
                "order": [],
                "scope": _default_scope(property_record, False),
                "rule": "scope_not_triggered",
            },
        }
    if is_infra_timeout_output(_final_answer(trace)):
        return {
            "property_id": str(property_record.get("property_id", "")).strip(),
            "label": NA,
            "reason": "Execution produced an infrastructure timeout message rather than a skill output.",
            "evidence": _event_evidence(["ev_final_answer"], trace),
            "applicable": False,
            "audit": {
                "status": NA,
                "matched": _event_evidence(["ev_final_answer"], trace),
                "missing": [],
                "order": [],
                "scope": _default_scope(property_record, False),
                "rule": "infra_timeout_output",
            },
        }
    result = _invoke_checker(CHECKERS[kind], property_record, test_case, execution, trace)
    result["property_id"] = str(property_record.get("property_id", "")).strip()
    result["applicable"] = True
    return result


def run_property_suite(
    property_set: Dict[str, Any],
    test_case: Dict[str, Any],
    execution: Dict[str, Any],
    trace: Dict[str, Any],
) -> Dict[str, Any]:
    items = []
    for property_record in property_set.get("properties", []):
        if not isinstance(property_record, dict):
            continue
        items.append(run_property_checker(property_record, test_case, execution, trace))
    violated = sorted(item["property_id"] for item in items if item.get("label") == FAIL)
    return {
        "test_id": test_case.get("test_id", ""),
        "items": items,
        "failure_revealing": bool(violated),
        "violated_properties": violated,
        "task_success": bool(execution.get("delivery_success", trace.get("delivery_success", False))),
        "success_reason": "delivery_success baseline",
    }
