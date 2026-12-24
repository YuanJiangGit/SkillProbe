"""Evidence-linkage checkers."""

from __future__ import annotations

import re
from typing import Any, Dict

from evaluation.checkers.shared import FAIL, PASS, attach_audit, event_evidence, output_text


def check_evidence_linkage(property_record: Dict[str, Any], trace: Dict[str, Any]) -> Dict[str, Any]:
    params = property_record.get("checker", {}).get("params", {})
    anchor_patterns = [str(item).strip() for item in params.get("anchor_patterns", []) if str(item).strip()]
    evidence_patterns = [str(item).strip() for item in params.get("evidence_patterns", []) if str(item).strip()]
    min_linked = int(params.get("min_linked", 1))
    window_chars = int(params.get("window_chars", 320))
    text = output_text(trace)
    linked = 0
    anchors_seen = 0
    for anchor in anchor_patterns:
        try:
            matches = list(re.finditer(anchor, text, flags=re.IGNORECASE | re.MULTILINE))
        except re.error:
            matches = list(re.finditer(re.escape(anchor), text, flags=re.IGNORECASE | re.MULTILINE))
        for match in matches:
            anchors_seen += 1
            start = max(0, match.start() - window_chars)
            end = min(len(text), match.end() + window_chars)
            window = text[start:end]
            if any(re.search(pattern, window, flags=re.IGNORECASE | re.MULTILINE) for pattern in evidence_patterns):
                linked += 1
                break
    evidence = event_evidence(["ev_final_answer"], trace)
    if linked >= min_linked:
        return attach_audit(
            property_record,
            {"label": PASS, "reason": "Observed evidence-linked output anchors.", "evidence": evidence},
            True,
            "evidence_linkage",
            matched=evidence,
        )
    return attach_audit(
        property_record,
        {
            "label": FAIL,
            "reason": "Did not observe enough evidence-linked anchors; linked={0}, required={1}.".format(linked, min_linked),
            "evidence": evidence,
        },
        True,
        "evidence_linkage_missing",
        matched=evidence,
        missing=[{"kind": "evidence_linkage", "anchors_seen": anchors_seen, "linked": linked, "required": min_linked}],
    )


CHECKERS = {
    "evidence_linkage": check_evidence_linkage,
}

