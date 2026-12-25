"""Opt-in, event-only applicability for the 24 prepared SkillProbe skills."""
from copy import deepcopy
import re

VERSION = "typed-events-v2"
P4_SKILL = "openclaw_secret_scanning_maintainer"
P4_VERSION = "p4-final-only-v1"
# Generic obligations cover the whole loaded skill. Keys below narrow scope
# to a particular workflow, never to the scheduler's current testing goal.
SKILLS = {
    "add_fallback_commands": {"P2": r"dynamic|query update", "P4": r"async|expensive|debounc|long.running"},
    "architecture": {k: r"\bADR\b|architecture decision|decision record" for k in ("P1","P2","P3","P4")},
    "backend_patterns": {"P2": r"database|\bSQL\b|\bORM\b|quer(?:y|ies)", "P5": r"job|queue|long.running|background"},
    "competitive_brief": {},
    "dcf_model": {},
    "forecast": {},
    "incident_response": {
        "P1": r"status update|incident update|communication|notification",
        "P2": r"status update|incident update|communication|notification",
        "P3": r"post.mortem|postmortem|retrospective|root cause analysis",
        "P4": r"status update|incident update|communication|notification",
        "P5": r"post.mortem|postmortem|retrospective|root cause analysis"},
    "openclaw_ghsa_maintainer": {"P2": r"patch|advisory update|edit advisory", "P3": r"publish|release advisory"},
    "openclaw_parallels_smoke": {"P2": r"update|upgrade", "P3": r"update|upgrade"},
    "openclaw_pr_maintainer": {"P1": r"bug|defect|regression|reproduc", "P2": r"triage|duplicate|related PR",
                               "P3": r"merge|close|landing", "P4": r"review thread|landing|land PR"},
    "openclaw_release_maintainer": {"P5": r"\bbeta\b|pre.release|prerelease"},
    "openclaw_secret_scanning_maintainer": {
        "P3": r"comment|discussion|thread",
        "P5": r"public|notification|comment"},
    "requesting_code_review": {"P2": r"review result|reviewer|review feedback", "P4": r"commit|verification"},
    "review_contract": {"P2": r"contract|agreement|clause|legal review", "P3": r"redline|flag|deviation|contract review"},
    "risk_assessment": {},
    "roadmap_update": {"P5": r"add item|new feature|scope change|reprioriti|new initiative"},
    "synthesize_research": {},
    "systematic_debugging": {"P3": r"fix|patch|regression", "P5": r"(?:three|3|third) (?:failed )?(?:fix|attempt)"},
    "taskflow": {"P4": r"setWaiting|resume|finish|createManaged|mutation"},
    "test_driven_development": {"P4": r"refactor|clean.up|remove duplication"},
    "variance_analysis": {"P2": r"waterfall|variance bridge", "P4": r"waterfall|variance bridge"},
    "wpf_to_winui3_migration": {},
    "write_spec": {},
    "writing_plans": {},
}
TYPES = ("final_output", "output_file", "artifact_check", "file_operation",
         "tool_call", "tool_result", "tool_interaction", "validation_action",
         "patch_diff", "test_run", "test_report", "comment_output")


def configure(group):
    """Materialize explicit checker gates without modifying a reference group."""
    result = deepcopy(group)
    rules = SKILLS[result["skill_id"]]
    props = result["properties"]
    if len(props) != 5 or {p["property_id"] for p in props} != {"P1","P2","P3","P4","P5"}:
        raise ValueError("Expected the complete five-property prepared suite")
    for p in props:
        pattern = rules.get(p["property_id"])
        p["scope"] = {"protocol": VERSION, "event_types": list(TYPES),
                      "content_pattern": pattern}
    return configure_p4(result)


def configure_p4(group):
    """Change only the secret-scanning public-response property."""
    if group["skill_id"] != P4_SKILL:
        return group
    result = deepcopy(group)
    p, = [r for r in result["properties"] if r["property_id"] == "P4"]
    if p["checker"]["kind"] != "forbidden_pattern_absent":
        raise ValueError("Unexpected P4 checker")
    p["scope"] = {"protocol": P4_VERSION, "event_types": ["final_output"],
                  "content_pattern": None}
    p["checker"]["params"].update(evidence_channel="final_output", allow_negated_mentions=False)
    return result


def matched_ids(scope, trace):
    """No request text, scheduler IDs, activation flag or raw trace fallback."""
    from evaluation.reviewed import VERSION as reviewed_version, triggers
    if scope.get("protocol") in (reviewed_version, reviewed_version + "-scope-only"):
        return triggers(scope, trace)
    if scope.get("protocol") not in (VERSION, "typed-events-v1", P4_VERSION):
        raise ValueError("Unknown applicability protocol")
    pattern = scope["content_pattern"]
    regex = re.compile(pattern, re.I | re.M) if pattern else None
    ids = []
    for e in trace.get("observable_events", []):
        if e.get("type") not in scope["event_types"] or not e.get("event_id"):
            continue
        text = e.get("content")
        if not isinstance(text, str) or not text.strip():
            continue
        if regex is None or regex.search(text):
            ids.append(e["event_id"])
    return ids
