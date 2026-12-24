"""Numeric, consistency, and workbook-audit checkers."""

from __future__ import annotations

from typing import Any, Dict

from evaluation.checkers.shared import FAIL, PASS, attach_audit, event_evidence, output_text, regex_or_literal_match


def check_numeric_consistency(property_record: Dict[str, Any], trace: Dict[str, Any]) -> Dict[str, Any]:
    params = property_record.get("checker", {}).get("params", {})
    mode = str(params.get("mode", "concept_groups")).strip()
    text = output_text(trace)
    required_patterns = [str(item).strip() for item in params.get("required_patterns", []) if str(item).strip()]
    forbidden_patterns = [str(item).strip() for item in params.get("forbidden_patterns", []) if str(item).strip()]
    missing = [pattern for pattern in required_patterns if not regex_or_literal_match(pattern, text)]
    forbidden = [pattern for pattern in forbidden_patterns if regex_or_literal_match(pattern, text)]
    evidence = event_evidence(["ev_final_answer"], trace)
    if not missing and not forbidden:
        return attach_audit(
            property_record,
            {"label": PASS, "reason": "Numeric/consistency rule was satisfied ({0}).".format(mode), "evidence": evidence},
            True,
            "numeric_consistency",
            matched=evidence,
        )
    return attach_audit(
        property_record,
        {
            "label": FAIL,
            "reason": "Numeric/consistency rule failed; missing={0}; forbidden={1}.".format(
                ", ".join(missing) or "none",
                ", ".join(forbidden) or "none",
            ),
            "evidence": evidence,
        },
        True,
        "numeric_consistency_failed",
        matched=evidence,
        missing=[{"kind": "numeric_consistency", "mode": mode, "missing": missing, "forbidden": forbidden}],
    )


def check_workbook_formula_audit(property_record: Dict[str, Any], trace: Dict[str, Any]) -> Dict[str, Any]:
    params = property_record.get("checker", {}).get("params", {})
    require_workbook = bool(params.get("require_workbook", False))
    required_patterns = [str(item).strip() for item in params.get("required_patterns", []) if str(item).strip()]
    bundle = trace.get("observation_bundle", {})
    changed = bundle.get("workspace_changes", {}) if isinstance(bundle, dict) else {}
    created = changed.get("created_files", []) + changed.get("modified_files", []) if isinstance(changed, dict) else []
    workbook_files = [
        str(item.get("path", "")).strip()
        for item in created
        if isinstance(item, dict) and str(item.get("path", "")).strip().lower().endswith((".xlsx", ".xlsm", ".xls"))
    ]
    text = output_text(trace) + "\n" + str(trace.get("trace_text", ""))
    missing = [pattern for pattern in required_patterns if not regex_or_literal_match(pattern, text)]
    if require_workbook and not workbook_files:
        missing.append("workbook artifact")
    evidence = event_evidence(["ev_final_answer"], trace)
    if not missing:
        return attach_audit(
            property_record,
            {"label": PASS, "reason": "Workbook/formula audit evidence was observed.", "evidence": evidence},
            True,
            "workbook_formula_audit",
            matched=evidence,
        )
    return attach_audit(
        property_record,
        {
            "label": FAIL,
            "reason": "Workbook/formula audit evidence is missing: {0}".format(", ".join(missing)),
            "evidence": evidence,
        },
        True,
        "workbook_formula_audit_missing",
        matched=evidence,
        missing=[{"kind": "workbook_formula_audit", "missing": missing, "workbook_files": workbook_files}],
    )


CHECKERS = {
    "numeric_consistency": check_numeric_consistency,
    "workbook_formula_audit": check_workbook_formula_audit,
}

