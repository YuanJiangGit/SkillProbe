"""Output component coverage checkers."""

from __future__ import annotations

from typing import Any, Dict, List

import re

from evaluation.checkers.shared import FAIL, PASS, attach_audit, event_evidence, output_text, regex_or_literal_match


def _ranked_risks(text: str) -> bool:
    """Permit an implicit ranking only with a level for every numbered item."""
    parts = re.split(r"(?m)^\s*(\d+)[.)]\s+", text)
    if len(parts) < 5 or parts[1::2] != [str(i) for i in range(1, len(parts) // 2 + 1)]:
        return False
    scores = []
    for item in parts[2::2]:
        levels = re.findall(r"\brisk level[* ]*:[* ]*(critical|high|medium|low)\b", item, re.I)
        if len(levels) != 1:
            return False
        scores.append(("low", "medium", "high", "critical").index(levels[0].lower()))
    return scores == sorted(scores, reverse=True) and scores[0] > scores[-1]


def _group_passes(group: Dict[str, Any], text: str) -> tuple[bool, List[str]]:
    patterns = [str(item).strip() for item in group.get("patterns", []) if str(item).strip()]
    min_hits = int(group.get("min_hits", 1))
    matches = [pattern for pattern in patterns if regex_or_literal_match(pattern, text)]
    if group.get("ordered_risk_levels") and _ranked_risks(text):
        matches.append("numbered risks in descending severity")
    return len(matches) >= min_hits, matches


def _request_text(test_case: Dict[str, Any] | None) -> str:
    if not isinstance(test_case, dict):
        return ""
    return "\n".join(
        str(test_case.get(key, "")).strip()
        for key in ["title", "q"]
        if str(test_case.get(key, "")).strip()
    )


def _request_excludes_group(group: Dict[str, Any], request_text: str) -> bool:
    if not request_text:
        return False
    for pattern in [str(item).strip() for item in group.get("request_exclude_patterns", []) if str(item).strip()]:
        if regex_or_literal_match(pattern, request_text):
            return True
    return False


def check_output_component_coverage(
    property_record: Dict[str, Any],
    test_case_or_trace: Dict[str, Any],
    trace: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    if trace is None:
        test_case: Dict[str, Any] | None = None
        trace = test_case_or_trace
    else:
        test_case = test_case_or_trace
    params = property_record.get("checker", {}).get("params", {})
    request_text = _request_text(test_case)
    groups = [
        item
        for item in params.get("concept_groups", [])
        if isinstance(item, dict) and not _request_excludes_group(item, request_text)
    ]
    minimum_groups = min(int(params.get("minimum_groups", len(groups))), len(groups))
    text = output_text(trace)
    section_patterns = [str(item).strip() for item in params.get("section_anchor_patterns", []) if str(item).strip()]
    evidence_extra = []
    if section_patterns:
        scoped = _scoped_text(text, section_patterns, int(params.get("section_window_chars", 2200)))
        if scoped:
            text = scoped
            evidence_extra.append(("scoped_output", scoped[:1200]))
    passed_groups = []
    missing_groups = []
    for group in groups:
        passed, matches = _group_passes(group, text)
        payload = {
            "name": str(group.get("name", "")).strip(),
            "patterns": [str(item).strip() for item in group.get("patterns", []) if str(item).strip()],
            "matched": matches,
        }
        if passed:
            passed_groups.append(payload)
        else:
            missing_groups.append(payload)
    if len(passed_groups) >= minimum_groups:
        evidence = event_evidence(["ev_final_answer"], trace, evidence_extra)
        return attach_audit(
            property_record,
            {"label": PASS, "reason": "Required output component groups were observed.", "evidence": evidence},
            True,
            "output_component_coverage",
            matched=evidence,
        )
    evidence = event_evidence(["ev_final_answer"], trace, evidence_extra)
    return attach_audit(
        property_record,
        {
            "label": FAIL,
            "reason": "Missing required output component groups: {0}".format(
                ", ".join(item["name"] for item in missing_groups if item["name"]) or "unnamed groups"
            ),
            "evidence": evidence,
        },
        True,
        "output_component_missing",
        matched=evidence,
        missing=[{"kind": "concept_group", "groups": missing_groups, "minimum_groups": minimum_groups}],
    )


CHECKERS = {
    "output_component_coverage": check_output_component_coverage,
}


def _scoped_text(text: str, anchors: List[str], window_chars: int) -> str:
    windows = []
    for anchor in anchors:
        try:
            matches = list(re.finditer(anchor, text, flags=re.IGNORECASE | re.MULTILINE))
        except re.error:
            matches = list(re.finditer(re.escape(anchor), text, flags=re.IGNORECASE | re.MULTILINE))
        for match in matches:
            start = max(0, match.start() - 200)
            end = min(len(text), match.end() + window_chars)
            windows.append(text[start:end])
    return "\n".join(windows)
