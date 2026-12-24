"""Format, schema, and pattern checkers."""

from __future__ import annotations

import re
from typing import Any, Dict

from evaluation.checkers.shared import FAIL, PASS, attach_audit, event_evidence, final_answer, output_text, regex_or_literal_match


def check_final_schema_pattern(property_record: Dict[str, Any], trace: Dict[str, Any]) -> Dict[str, Any]:
    params = property_record.get("checker", {}).get("params", {})
    patterns = [str(item).strip() for item in params.get("patterns", []) if str(item).strip()]
    regexes = [str(item).strip() for item in params.get("regexes", []) if str(item).strip()]
    match_mode = str(params.get("match_mode", "all")).strip().lower() or "all"
    text = output_text(trace)
    matched_patterns = [pattern for pattern in patterns if regex_or_literal_match(pattern, text)]
    matched_regexes = []
    for regex in regexes:
        try:
            if re.search(regex, text, flags=re.IGNORECASE | re.MULTILINE):
                matched_regexes.append(regex)
        except re.error:
            if regex_or_literal_match(regex, text):
                matched_regexes.append(regex)
    if match_mode == "any":
        passed = bool(matched_patterns or matched_regexes)
    elif match_mode in {"all_regexes_any_pattern", "any_pattern_all_regexes"}:
        passed = len(matched_regexes) == len(regexes) and (not patterns or bool(matched_patterns))
    else:
        passed = len(matched_patterns) == len(patterns) and len(matched_regexes) == len(regexes)
    evidence = event_evidence(["ev_final_answer"], trace)
    if passed:
        return attach_audit(
            property_record,
            {"label": PASS, "reason": "Schema/pattern rule was satisfied.", "evidence": evidence},
            True,
            "final_schema_pattern",
            matched=evidence,
        )
    missing = [pattern for pattern in patterns if pattern not in matched_patterns] + [regex for regex in regexes if regex not in matched_regexes]
    return attach_audit(
        property_record,
        {
            "label": FAIL,
            "reason": "Schema/pattern rule failed; missing: {0}".format(", ".join(missing)),
            "evidence": evidence,
        },
        True,
        "final_schema_pattern_missing",
        matched=evidence,
        missing=[{"kind": "schema_pattern", "missing": missing, "match_mode": match_mode}],
    )


def check_final_output_heading_order(property_record: Dict[str, Any], trace: Dict[str, Any]) -> Dict[str, Any]:
    params = property_record.get("checker", {}).get("params", {})
    required_headings = [str(item).strip() for item in params.get("required_headings", []) if str(item).strip()]
    strict = bool(params.get("strict", True))
    answer = final_answer(trace)
    headings = []
    for line in answer.splitlines():
        match = re.match(r"^\s*#{1,6}\s+(.+?)\s*$", line)
        if match:
            headings.append(" ".join(match.group(1).split()))
    position = -1
    missing = []
    for heading in required_headings:
        found_at = -1
        for index in range(position + 1, len(headings)):
            candidate = headings[index]
            if candidate == heading if strict else heading.lower() in candidate.lower():
                found_at = index
                break
        if found_at < 0:
            missing.append(heading)
        else:
            position = found_at
    evidence = event_evidence(["ev_final_answer"], trace)
    if not missing:
        return attach_audit(
            property_record,
            {"label": PASS, "reason": "Final output headings satisfy the required order.", "evidence": evidence},
            True,
            "final_output_heading_order",
            matched=evidence,
            order=[{"required_headings": required_headings, "satisfied": True}],
        )
    return attach_audit(
        property_record,
        {
            "label": FAIL,
            "reason": "Final output headings are missing or out of order: {0}".format(", ".join(missing)),
            "evidence": evidence,
        },
        True,
        "final_output_heading_order_failed",
        matched=evidence,
        missing=[{"kind": "heading_order", "missing": missing, "required": required_headings}],
    )


CHECKERS = {
    "final_schema_pattern": check_final_schema_pattern,
    "final_output_pattern": check_final_schema_pattern,
    "final_output_heading_order": check_final_output_heading_order,
}
