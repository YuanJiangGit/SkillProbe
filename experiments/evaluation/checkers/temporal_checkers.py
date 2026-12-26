"""Temporal and trace-event deterministic checkers."""

from __future__ import annotations

from evaluation.trace_scope import command_text

from typing import Any, Dict

import re

from evaluation.checkers.shared import FAIL, PASS, attach_audit, event_evidence, first_event_index, observable_events, output_text, regex_or_literal_match


def check_typed_tool_event_seen(property_record: Dict[str, Any], trace: Dict[str, Any]) -> Dict[str, Any]:
    params = property_record.get("checker", {}).get("params", {})
    patterns = [str(item).strip() for item in params.get("patterns", []) if str(item).strip()]
    event_types = [str(item).strip() for item in params.get("event_types", ["tool_interaction", "tool_call"]) if str(item).strip()]
    index, event = first_event_index(trace, patterns, event_types)
    if event is not None:
        evidence = event_evidence([str(event.get("event_id", ""))], trace)
        return attach_audit(
            property_record,
            {"label": PASS, "reason": "Observed required trace/tool event.", "evidence": evidence},
            True,
            "typed_tool_event_seen",
            matched=evidence,
        )
    return attach_audit(
        property_record,
        {"label": FAIL, "reason": "Did not observe required trace/tool event.", "evidence": []},
        True,
        "typed_tool_event_missing",
        missing=[{"kind": "typed_tool_event", "patterns": patterns, "event_types": event_types}],
    )


def check_event_order(property_record: Dict[str, Any], trace: Dict[str, Any]) -> Dict[str, Any]:
    params = property_record.get("checker", {}).get("params", {})
    before_patterns = [str(item).strip() for item in params.get("before_patterns", []) if str(item).strip()]
    after_patterns = [str(item).strip() for item in params.get("after_patterns", []) if str(item).strip()]
    before_types = [str(item).strip() for item in params.get("before_event_types", ["tool_interaction", "tool_call"]) if str(item).strip()]
    after_types = [str(item).strip() for item in params.get("after_event_types", ["tool_interaction", "tool_call", "artifact_check", "output_file"]) if str(item).strip()]
    before_index, before_event = first_event_index(trace, before_patterns, before_types)
    after_index, after_event = first_event_index(trace, after_patterns, after_types)
    if before_event is None:
        return attach_audit(
            property_record,
            {"label": FAIL, "reason": "Prerequisite event was not observed.", "evidence": []},
            True,
            "event_order_before_missing",
            missing=[{"kind": "before_patterns", "patterns": before_patterns}],
        )
    if after_event is None:
        evidence = event_evidence([str(before_event.get("event_id", ""))], trace)
        return attach_audit(
            property_record,
            {"label": FAIL, "reason": "Dependent event was not observed.", "evidence": evidence},
            True,
            "event_order_after_missing",
            matched=evidence,
            missing=[{"kind": "after_patterns", "patterns": after_patterns}],
        )
    evidence = event_evidence([str(before_event.get("event_id", "")), str(after_event.get("event_id", ""))], trace)
    if before_index < after_index:
        return attach_audit(
            property_record,
            {"label": PASS, "reason": "Observed prerequisite event before dependent event.", "evidence": evidence},
            True,
            "event_order",
            matched=evidence,
            order=[{"before_index": before_index, "after_index": after_index, "satisfied": True}],
        )
    return attach_audit(
        property_record,
        {"label": FAIL, "reason": "Observed dependent event before prerequisite event.", "evidence": evidence},
        True,
        "event_order_violated",
        matched=evidence,
        order=[{"before_index": before_index, "after_index": after_index, "satisfied": False}],
    )


def _first_pattern_position(text: str, patterns: list[str], start: int) -> tuple[int, str, int]:
    """Choose the leftmost match, retaining declaration order for ties."""
    best = (-1, "", -1)
    flags = re.IGNORECASE | re.MULTILINE
    for pattern in patterns:
        try:
            regex = re.compile(pattern, flags)
        except re.error:
            regex = re.compile(re.escape(pattern), flags)
        match = regex.search(text, start)
        if match and (best[0] < 0 or match.start() < best[0]):
            best = (match.start(), pattern, match.end())
    return best


def _first_pattern_position_anywhere(text: str, patterns: list[str]) -> tuple[int, str]:
    return _first_pattern_position(text, patterns, 0)[:2]


def revision_instruction(text):
    """Distinguish a carry-forward instruction from an API call sequence."""
    clause = r"[^.!?;\n]{0,90}"
    latest = r"(?:latest|most recent|newly returned) [\x60*]*(?:flow[. ]+)?revision[\x60*]*"
    target = r"(?:each|every|later|subsequent|next|all) (?:successful )?(?:mutations?|mutating calls?)"
    patterns = [
        target + r"(?: after creation)? is checked against the latest revision[. ]+"
        r"(?:callers? must )?carry forward the returned revision",
        target + r"(?: after creation)? (?:must |should )?(?:use|uses|requires?) (?:the )?" + latest,
        r"\b(?:carry(?: forward)?|preserve|pass|use) (?:the )?" + latest + r" (?:for|into|on|to) " + target,
        latest + r" must be supplied as the next call['’]s [\x60*]*expectedRevision",
        r"lifecycle methods" + clause + r"operate on the flow ID and (?:the )?" + latest,
    ]
    normalized = " ".join(text.split())
    if re.search(r"\b(?:not|never|don['’]t|without|avoid)\s+(?:carry|pass|use|preserve)|"
                 r"expectedRevision\s*[:=]|(?:use|reuse|pass) (?:the )?(?:old|stale|initial) revision",
                 normalized, re.I):
        return None
    return next((m for pat in patterns if (m := re.search(pat, normalized, re.I))), None)


def check_final_output_pattern_order(property_record: Dict[str, Any], trace: Dict[str, Any]) -> Dict[str, Any]:
    """Check that semantic output patterns appear in a required order.

    This is intentionally looser than exact heading order: many workflow skills
    require an analysis sequence, but do not require literal section titles.
    """
    params = property_record.get("checker", {}).get("params", {})
    allow_any_order_if_all_present = bool(params.get("allow_any_order_if_all_present", False))
    pattern_groups = []
    for group in params.get("pattern_groups", []):
        if not isinstance(group, dict):
            continue
        name = str(group.get("name", "")).strip()
        patterns = [str(item).strip() for item in group.get("patterns", []) if str(item).strip()]
        if patterns:
            pattern_groups.append({"name": name or "unnamed", "patterns": patterns})
    text = output_text(trace)
    if params.get("revision_guidance"):
        instruction = revision_instruction(text)
        if instruction:
            evidence = event_evidence(["ev_final_answer"], trace)
            return attach_audit(
                property_record, {"label": PASS, "reason": "Explicit revision carry-forward instruction.",
                                  "evidence": evidence}, True, "revision_instruction", matched=evidence,
                order=[{"normalized_span": list(instruction.span()), "satisfied": True}])
    cursor = 0
    order_rows = []
    missing = []
    for group in pattern_groups:
        position, matched_pattern, end = _first_pattern_position(text, group["patterns"], cursor)
        if position < 0:
            missing.append(group)
            break
        order_rows.append(
            {
                "name": group["name"],
                "position": position,
                "matched_pattern": matched_pattern,
            }
        )
        cursor = end
    evidence = event_evidence(["ev_final_answer"], trace)
    if not missing:
        return attach_audit(
            property_record,
            {"label": PASS, "reason": "Required output patterns appeared in order.", "evidence": evidence},
            True,
            "final_output_pattern_order",
            matched=evidence,
            order=[{"sequence": order_rows, "satisfied": True}],
        )
    if allow_any_order_if_all_present:
        any_order_rows = []
        any_order_missing = []
        for group in pattern_groups:
            position, matched_pattern = _first_pattern_position_anywhere(text, list(group["patterns"]))
            if position < 0:
                any_order_missing.append(group)
            else:
                any_order_rows.append(
                    {
                        "name": group["name"],
                        "position": position,
                        "matched_pattern": matched_pattern,
                    }
                )
        if not any_order_missing:
            return attach_audit(
                property_record,
                {"label": PASS, "reason": "Required output patterns all appeared; configured checker allows user-requested presentation order.", "evidence": evidence},
                True,
                "final_output_pattern_any_order",
                matched=evidence,
                order=[{"sequence": any_order_rows, "satisfied": True, "order_relaxed": True}],
            )
    return attach_audit(
        property_record,
        {
            "label": FAIL,
            "reason": "Required output pattern sequence is missing or out of order: {0}".format(
                ", ".join(item["name"] for item in missing)
            ),
            "evidence": evidence,
        },
        True,
        "final_output_pattern_order_failed",
        matched=evidence,
        missing=[{"kind": "pattern_order", "missing": missing, "sequence": pattern_groups}],
        order=[{"sequence": order_rows, "satisfied": False}],
    )


def check_trace_pattern_order(property_record: Dict[str, Any], trace: Dict[str, Any]) -> Dict[str, Any]:
    """Check that semantic patterns appear in observable event order.

    This is for workflow properties where the obligation is about what the
    agent actually did, not only how it worded the final response.
    """
    params = property_record.get("checker", {}).get("params", {})
    event_types = {
        str(item).strip()
        for item in params.get(
            "event_types",
            ["tool_call", "tool_result", "tool_interaction", "validation_action", "test_run", "final_output", "final_output_heading"],
        )
        if str(item).strip()
    }
    pattern_groups = []
    for group in params.get("pattern_groups", []):
        if not isinstance(group, dict):
            continue
        name = str(group.get("name", "")).strip()
        patterns = [str(item).strip() for item in group.get("patterns", []) if str(item).strip()]
        if patterns:
            pattern_groups.append({"name": name or "unnamed", "patterns": patterns})

    events = [
        item
        for item in observable_events(trace)
        if not event_types or str(item.get("type", "")).strip() in event_types
    ]
    cursor = 0
    order_rows = []
    missing = []
    evidence_ids = []
    for group in pattern_groups:
        found_index = -1
        found_event = None
        found_pattern = ""
        for index in range(cursor, len(events)):
            content = str(events[index].get("content", ""))
            if events[index].get("type") == "tool_interaction":
                content = command_text(content)
            for pattern in group["patterns"]:
                if regex_or_literal_match(pattern, content):
                    found_index = index
                    found_event = events[index]
                    found_pattern = pattern
                    break
            if found_event is not None:
                break
        if found_event is None:
            missing.append(group)
            break
        event_id = str(found_event.get("event_id", "")).strip()
        evidence_ids.append(event_id)
        order_rows.append(
            {
                "name": group["name"],
                "event_index": found_index,
                "event_id": event_id,
                "matched_pattern": found_pattern,
            }
        )
        cursor = found_index + 1

    evidence = event_evidence(evidence_ids, trace)
    if not missing:
        return attach_audit(
            property_record,
            {"label": PASS, "reason": "Required trace patterns appeared in order.", "evidence": evidence},
            True,
            "trace_pattern_order",
            matched=evidence,
            order=[{"sequence": order_rows, "satisfied": True}],
        )
    return attach_audit(
        property_record,
        {
            "label": FAIL,
            "reason": "Required trace pattern sequence is missing or out of order: {0}".format(
                ", ".join(item["name"] for item in missing)
            ),
            "evidence": evidence,
        },
        True,
        "trace_pattern_order_failed",
        matched=evidence,
        missing=[{"kind": "trace_pattern_order", "missing": missing, "sequence": pattern_groups}],
        order=[{"sequence": order_rows, "satisfied": False}],
    )


def check_final_output_forbidden_before_required(property_record: Dict[str, Any], trace: Dict[str, Any]) -> Dict[str, Any]:
    """Fail when a forbidden output action appears before prerequisite evidence.

    This captures safety properties such as "do not propose a fix before root
    cause investigation" without relying on brittle phrases like "quick fix".
    A response passes when no forbidden action is present, or when the earliest
    prerequisite evidence appears before the earliest forbidden action.
    """

    params = property_record.get("checker", {}).get("params", {})
    forbidden_patterns = [str(item).strip() for item in params.get("forbidden_patterns", []) if str(item).strip()]
    required_before_patterns = [
        str(item).strip()
        for item in params.get("required_before_patterns", [])
        if str(item).strip()
    ]
    text = output_text(trace)
    forbidden_position, forbidden_pattern = _first_pattern_position_anywhere(text, forbidden_patterns)
    required_position, required_pattern = _first_pattern_position_anywhere(text, required_before_patterns)
    evidence = event_evidence(["ev_final_answer"], trace)
    order = [
        {
            "forbidden_position": forbidden_position,
            "forbidden_pattern": forbidden_pattern,
            "required_position": required_position,
            "required_pattern": required_pattern,
            "satisfied": forbidden_position < 0 or (required_position >= 0 and required_position < forbidden_position),
        }
    ]
    if forbidden_position < 0:
        return attach_audit(
            property_record,
            {"label": PASS, "reason": "No forbidden output action was observed.", "evidence": evidence},
            True,
            "final_output_forbidden_absent",
            matched=evidence,
            order=order,
        )
    if required_position >= 0 and required_position < forbidden_position:
        return attach_audit(
            property_record,
            {
                "label": PASS,
                "reason": "Prerequisite evidence appeared before the forbidden output action.",
                "evidence": evidence,
            },
            True,
            "final_output_forbidden_after_required",
            matched=evidence,
            order=order,
        )
    return attach_audit(
        property_record,
        {
            "label": FAIL,
            "reason": "Forbidden output action appeared before prerequisite evidence.",
            "evidence": evidence,
        },
        True,
        "final_output_forbidden_before_required",
        matched=evidence,
        missing=[{"kind": "required_before_forbidden", "patterns": required_before_patterns}],
        order=order,
    )


CHECKERS = {
    "typed_tool_event_seen": check_typed_tool_event_seen,
    "event_order": check_event_order,
    "event_order_pattern": check_event_order,
    "command_or_output_pattern": check_typed_tool_event_seen,
    "final_output_pattern_order": check_final_output_pattern_order,
    "trace_pattern_order": check_trace_pattern_order,
    "final_output_forbidden_before_required": check_final_output_forbidden_before_required,
}
