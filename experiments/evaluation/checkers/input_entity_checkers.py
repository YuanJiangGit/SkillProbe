"""Input-entity coverage checkers."""

from __future__ import annotations

import re
from typing import Any, Dict, List

from evaluation.checkers.shared import FAIL, PASS, attach_audit, event_evidence, lower_text, output_text


def _extract_entities_from_request(q: str, params: Dict[str, Any]) -> List[str]:
    explicit = [str(item).strip() for item in params.get("entities", []) if str(item).strip()]
    if explicit:
        return explicit
    regex = str(params.get("entity_regex", "")).strip()
    if regex:
        try:
            extracted = []
            flags = re.MULTILINE
            if bool(params.get("ignore_case", False)):
                flags |= re.IGNORECASE
            for match in re.finditer(regex, q, flags=flags):
                groups = [item for item in match.groups() if item]
                if groups:
                    extracted.extend(groups)
                else:
                    extracted.append(match.group(0))
            return _clean_entities(_split_compound_entities(extracted), params)
        except re.error:
            return []
    marker = str(params.get("after_marker", "")).strip()
    if marker and marker.lower() in q.lower():
        tail = q.lower().split(marker.lower(), 1)[1]
        raw = re.split(r"[\n.;]", tail, 1)[0]
        return _clean_entities(re.split(r",| and | vs | against ", raw), params)
    return []


def _split_compound_entities(values: List[str]) -> List[str]:
    """Split regex captures that accidentally include list separators."""
    output: List[str] = []
    for value in values:
        parts = re.split(r"\s+(?:and|versus|vs\.?|against)\s+", str(value).strip(), flags=re.IGNORECASE)
        output.extend(part for part in parts if part.strip())
    return output


def _clean_entities(values: List[str], params: Dict[str, Any]) -> List[str]:
    max_words = int(params.get("max_entity_words", 4))
    stop_markers = [
        " for ",
        " against ",
        " with ",
        " while ",
        " then ",
        " to ",
        " and our ",
        " against our ",
    ]
    cleaned = []
    seen = set()
    for value in values:
        text = str(value).strip(" -*`'\".,:;()[]{}")
        for marker in stop_markers:
            idx = text.lower().find(marker)
            if idx > 0:
                text = text[:idx].strip(" -*`'\".,:;()[]{}")
        words = text.split()
        if not words or len(words) > max_words:
            continue
        if not any(char.isalpha() for char in text):
            continue
        key = text.lower()
        if key in seen:
            continue
        cleaned.append(text)
        seen.add(key)
    return sorted(cleaned)


def check_input_entity_coverage(property_record: Dict[str, Any], test_case: Dict[str, Any], trace: Dict[str, Any]) -> Dict[str, Any]:
    params = property_record.get("checker", {}).get("params", {})
    entities = _extract_entities_from_request(str(test_case.get("q", "")), params)
    min_coverage = float(params.get("min_coverage", 1.0))
    if not entities:
        return attach_audit(
            property_record,
            {"label": FAIL, "reason": "No input entities could be extracted for coverage checking.", "evidence": []},
            True,
            "input_entity_extraction_empty",
            missing=[{"kind": "input_entities", "rule": params}],
        )
    text = lower_text(output_text(trace))
    covered = [entity for entity in entities if lower_text(entity) in text]
    missing = [entity for entity in entities if entity not in covered]
    ratio = len(covered) / max(1, len(entities))
    evidence = event_evidence(["ev_final_answer"], trace)
    if ratio >= min_coverage:
        return attach_audit(
            property_record,
            {"label": PASS, "reason": "Covered {0}/{1} input entities.".format(len(covered), len(entities)), "evidence": evidence},
            True,
            "input_entity_coverage",
            matched=evidence,
        )
    return attach_audit(
        property_record,
        {
            "label": FAIL,
            "reason": "Missing input entities in output: {0}".format(", ".join(missing)),
            "evidence": evidence,
        },
        True,
        "input_entity_missing",
        matched=evidence,
        missing=[{"kind": "input_entities", "missing": missing, "covered": covered, "required_ratio": min_coverage}],
    )


CHECKERS = {
    "input_entity_coverage": check_input_entity_coverage,
}
