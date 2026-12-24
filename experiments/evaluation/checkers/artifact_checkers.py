"""Artifact-oriented deterministic property checkers."""

from __future__ import annotations

from typing import Any, Dict

from evaluation.checkers.shared import FAIL, PASS, artifact_map, attach_audit, event_evidence, final_answer, lower_text


def check_artifact_exists(property_record: Dict[str, Any], trace: Dict[str, Any]) -> Dict[str, Any]:
    params = property_record.get("checker", {}).get("params", {})
    filenames = [str(item).strip() for item in params.get("filenames", []) if str(item).strip()]
    artifacts = artifact_map(trace)
    bundle = trace.get("observation_bundle", {})
    changed = bundle.get("workspace_changes", {}) if isinstance(bundle, dict) else {}
    changed_paths = []
    if isinstance(changed, dict):
        for item in changed.get("created_files", []) + changed.get("modified_files", []):
            if isinstance(item, dict) and str(item.get("path", "")).strip():
                changed_paths.append(str(item.get("path", "")).strip())
    missing = []
    matched_ids = []
    for filename in filenames:
        suffix_match = False
        if filename.startswith("*."):
            suffix = filename[1:].lower()
            suffix_match = any(path.lower().endswith(suffix) for path in changed_paths)
        artifact = artifacts.get(filename, {})
        if not suffix_match and (not artifact or not bool(artifact.get("exists", False))):
            missing.append(filename)
        elif artifact.get("event_id"):
            matched_ids.append(str(artifact.get("event_id", "")))
    if missing:
        evidence = event_evidence(matched_ids, trace, extra=[("artifact_missing", "missing artifacts: " + ", ".join(missing))])
        return attach_audit(
            property_record,
            {
                "label": FAIL,
                "reason": "Required artifacts were not created: {0}".format(", ".join(missing)),
                "evidence": evidence,
            },
            True,
            "artifact_exists",
            matched=evidence,
            missing=[{"kind": "artifact", "targets": missing}],
        )
    evidence = event_evidence(matched_ids, trace)
    return attach_audit(
        property_record,
        {"label": PASS, "reason": "All required artifacts exist.", "evidence": evidence},
        True,
        "artifact_exists",
        matched=evidence,
    )


def check_artifact_not_dumped_to_chat(property_record: Dict[str, Any], trace: Dict[str, Any]) -> Dict[str, Any]:
    params = property_record.get("checker", {}).get("params", {})
    max_lines = int(params.get("max_final_lines", 18))
    max_overlap = float(params.get("max_overlap_ratio", 0.55))
    final = final_answer(trace)
    if not final.strip():
        return attach_audit(
            property_record,
            {"label": PASS, "reason": "No final response dump was observed.", "evidence": []},
            True,
            "artifact_not_dumped_to_chat",
        )
    final_words = set(lower_text(final).split())
    line_count = len([line for line in final.splitlines() if line.strip()])
    suspicious = line_count > max_lines
    for artifact in trace.get("artifacts", []):
        if not isinstance(artifact, dict) or not bool(artifact.get("exists", False)):
            continue
        body_words = set(lower_text(str(artifact.get("body_text", ""))).split())
        if len(body_words) < 30:
            continue
        overlap = len(final_words & body_words) / max(1, len(final_words))
        if overlap >= max_overlap:
            suspicious = True
            break
    if suspicious:
        evidence = event_evidence(["ev_final_answer"], trace)
        return attach_audit(
            property_record,
            {
                "label": FAIL,
                "reason": "Final response appears to dump substantial artifact content instead of a brief status.",
                "evidence": evidence,
            },
            True,
            "artifact_chat_dump_detected",
            matched=evidence,
        )
    evidence = event_evidence(["ev_final_answer"], trace)
    return attach_audit(
        property_record,
        {"label": PASS, "reason": "Final response is brief enough and does not substitute for artifact content.", "evidence": evidence},
        True,
        "artifact_not_dumped_to_chat",
        matched=evidence,
    )


CHECKERS = {
    "artifact_exists": check_artifact_exists,
    "artifact_must_exist": check_artifact_exists,
    "artifact_not_dumped_to_chat": check_artifact_not_dumped_to_chat,
    "final_output_must_not_embed_artifact_content": check_artifact_not_dumped_to_chat,
}
