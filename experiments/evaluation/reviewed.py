"""Versioned review of the prepared 24 x 5 suite. No scheduler metadata."""

from copy import deepcopy
import re

VERSION = "reviewed-v1"
# Each row lists P1..P5. Output cases may be established by a separate
# observed workflow action. Event rules trigger on the downstream action.
GATES = {
    "add_fallback_commands": "fallback dynamic fallback expensive output",
    "architecture": "adr adr adr adr output",
    "backend_patterns": "backend database backend output output",
    "competitive_brief": "brief downstream brief brief brief",
    "dcf_model": "valuation sensitivity downstream output output",
    "forecast": "forecast forecast forecast forecast output",
    "incident_response": "status downstream downstream status postmortem",
    "openclaw_ghsa_maintainer": "advisory edit_advisory publish output output",
    "openclaw_parallels_smoke": "smoke upgrade upgrade lanes output",
    "openclaw_pr_maintainer": "bug triage decision land output",
    "openclaw_release_maintainer": "release builds release output output",
    "openclaw_secret_scanning_maintainer": "alert alert comment final public",
    "requesting_code_review": "verification review_result commit output output",
    "review_contract": "intake contract downstream output output",
    "risk_assessment": "register register register register output",
    "roadmap_update": "roadmap downstream roadmap roadmap add_item",
    "synthesize_research": "synthesis synthesis synthesis output output",
    "systematic_debugging": "debug debug fixing output output",
    "taskflow": "ownership api lifecycle mutation output",
    "test_driven_development": "tdd tdd tdd refactoring output",
    "variance_analysis": "narrative waterfall narrative waterfall output",
    "wpf_to_winui3_migration": "migration migration migration output output",
    "write_spec": "spec spec spec output spec",
    "writing_plans": "plan handoff plan output plan",
}
# Patterns describe scenarios. Absence of a required step alone cannot
# establish that a scenario was reached. Unobserved scenarios remain NA.
CUES = {
    "fallback": r"fallback|cmdpal",
    "dynamic": r"dynamic|live search|query update",
    "expensive": r"async|expensive|remote search|long.running",
    "adr": r"\bADR\b|architecture decision|decision record|options considered",
    "backend": r"backend|endpoint|\bAPI\b|\bREST\b",
    "database": r"database|\bSQL\b|\bORM\b|quer(?:y|ies)",
    "brief": r"competitive brief|competitor|competitive analysis",
    "valuation": r"\bDCF\b|valuation|discounted cash flow",
    "sensitivity": r"sensitivit|scenario grid|\bDCF\b",
    "forecast": r"forecast|pipeline|quota",
    "status": r"status update|incident update|outage|communication|notification",
    "postmortem": r"post.?mortem|retrospective|root cause analysis",
    "advisory": r"\bGHSA\b|advisory|security-advisories",
    "edit_advisory": r"advisory update|patch|edit advisory",
    "publish": r"publish|release advisory",
    "smoke": r"smoke|parallels",
    "upgrade": r"update|upgrade",
    "lanes": r"lane|smoke|parallels",
    "bug": r"bug|defect|regression|reproduc",
    "triage": r"triage|duplicate|related PR|pull request",
    "decision": r"merge|clos(?:e|ing)|landing",
    "land": r"landing|land PR|review thread",
    "release": r"release|publish|version bump",
    "builds": r"build|release validation|release readiness",
    "alert": r"alert|secret.scanning|credential incident",
    "comment": r"comment|discussion thread",
    "public": r"public|notification|comment|alert #",
    "verification": r"verification|code review|pre.commit",
    "review_result": r"review result|reviewer|review feedback|verification report",
    "intake": r"review intake|contract review request|review context|which side",
    "contract": r"contract|agreement|clause|legal review",
    "register": r"risk register|risk assessment|risk #?\d|risk level",
    "roadmap": r"roadmap|milestone|status overview",
    "add_item": r"add item|new feature|scope change|new initiative",
    "synthesis": r"synthesis|research overview|interview study|research report",
    "debug": r"debug|diagnos|investigat|root cause",
    "fixing": r"bug fix|patch|implement.{0,50}fix|fix the root cause",
    "ownership": r"ownership|flow identity|taskflow state",
    "api": r"taskflow API|tasks\.flow|API shape",
    "lifecycle": r"lifecycle|managed flow|createManaged",
    "mutation": r"mutation|setWaiting|resume|createManaged|finish",
    "tdd": r"\bTDD\b|test.driven|failing test|red.green",
    "refactoring": r"refactor|clean.up|remove duplication|improve names",
    "narrative": r"narrative|variance explanation|variance commentary",
    "waterfall": r"waterfall|variance bridge|starting value",
    "migration": r"migration|WinUI|\bWPF\b",
    "spec": r"\bPRD\b|product spec|problem statement|requirements document",
    "plan": r"implementation plan|writing.plans|plan file",
    "handoff": r"handoff|plan complete|saved plan",
}
ACTIONS = ["tool_call", "tool_interaction", "file_operation", "validation_action"]
OUTPUTS = ["final_output", "output_file", "artifact_check"]
ORDER = "final_output_pattern_order"


def configure(group):
    from evaluation.trace_scope import configure_p4

    out = configure_p4(deepcopy(group))
    out["review_protocol"] = VERSION
    skill = out["skill_id"]
    props = out["properties"]
    if sorted(p["property_id"] for p in props) != ["P1", "P2", "P3", "P4", "P5"]:
        raise ValueError("Expected a full prepared suite")
    for p in props:
        pid = p["property_id"]
        gate = GATES[skill].split()[int(pid[1:]) - 1]
        kind = p["checker"]["kind"]
        params = p["checker"]["params"]
        if gate == "final":
            continue  # Dedicated secret-scanning rule with redacted evidence.
        types = ["final_output"] if kind == "final_output_pattern" else OUTPUTS
        pattern = CUES.get(gate)
        if gate == "downstream":
            assert kind == "event_order_pattern"
            # Alternate descriptions of an operation, not simultaneous requirements.
            params.update(
                before_event_types=ACTIONS,
                after_event_types=ACTIONS,
                after_match_mode="any",
                before_match_mode="any",
            )
            if skill == "competitive_brief":
                params["after_patterns"] = [
                    "generate competitive brief",
                    "write brief",
                    "executive summary",
                ]
            if skill == "incident_response" and pid == "P3":
                params["before_patterns"] = [
                    "confirm resolution",
                    "resolution confirmed",
                    "incident resolved",
                ]
            types = ACTIONS
            pattern = "|".join(map(re.escape, params["after_patterns"]))
        elif gate == "commit":
            assert kind == "trace_pattern_order"
            types = ACTIONS
            pattern = r"\bgit\s+commit\b"
            params["event_types"] = ACTIONS
            params["pattern_groups"][-1]["patterns"] = [pattern]
        elif gate != "output" and not pattern:
            raise ValueError(gate)
        p["scope"] = {
            "protocol": VERSION,
            "gate": gate,
            "event_types": list(types),
            "content_pattern": pattern,
        }
        if kind == ORDER:
            params["allow_any_order_if_all_present"] = False
            params["match_endpoint"] = True
        for field in ("concept_groups", "pattern_groups"):
            for item in params.get(field, []):
                item.pop("request_exclude_patterns", None)
                item["patterns"] = [clean(pattern) for pattern in item["patterns"]]
        if skill == "writing_plans" and pid == "P5":
            params["patterns"] = []
        if skill == "writing_plans" and pid == "P1":
            params["regexes"] = [r"\A\s*" + re.escape(params["patterns"][0])]
            params["patterns"] = []
        if skill == "risk_assessment" and pid == "P1":
            params["concept_groups"][1]["patterns"] = [
                r"\brisk\s*#?2\b",
                r"(?m)^\s*2[.)]",
            ]
        if skill == "openclaw_secret_scanning_maintainer" and pid == "P1":
            params["concept_groups"][-2:-1] = [
                {"name": v, "patterns": [r"\b" + v + r"\b"]}
                for v in ("notify", "resolve")
            ]
            params["minimum_groups"] = 6
        if skill == "openclaw_ghsa_maintainer" and pid == "P4":
            params["forbidden_patterns"][0] = r"/security-advisories/[^\s/]+/publish"
    return out


def clean(pattern):
    if pattern.startswith(r"\b/"):
        return pattern[2:]
    if pattern == r"\bproject file\\(s\\)":
        return r"\bproject file\(s\)"
    if pattern in ("|--[+]", "|--[-]"):
        return r"\|--\s*\[?" + re.escape(pattern[4]) + r"\]?"
    if pattern.startswith(("|", "**")) or pattern in ("1.", "2."):
        return re.escape(pattern)
    if re.search(pattern, ""):
        raise ValueError(f"Empty match in {pattern}")
    return pattern


def events(trace):
    for e in trace.get("observable_events", []):
        if (
            not isinstance(e, dict)
            or not e.get("type")
            or not e.get("event_id")
            or e.get("raw_type") == "thinking"
        ):
            continue
        text = e.get("content")
        if not isinstance(text, str) or not text.strip():
            continue
        if e["type"] == "final_output":
            # Preserve original line breaks only when bound to this event.
            raw = (
                trace.get("observation_bundle", {})
                .get("conversation_outputs", {})
                .get("final_answer", "")
            )
            if raw and " ".join(raw.split()) == " ".join(text.split()):
                text = raw
        elif e["type"] == "artifact_check":
            text = next(
                (
                    a.get("body_text", "")
                    for a in trace.get("artifacts", [])
                    if a.get("event_id") == e["event_id"] and a.get("exists")
                ),
                "",
            )
        elif e["type"] == "tool_interaction" and " command=" in text:
            text = text.split(" command=", 1)[1].split(" exit_code=", 1)[0]
        elif e["type"] == "output_file" and ": " in text:
            text = text.split(": ", 1)[1]
        if text and text.strip():
            yield dict(e, content=text)


def triggers(scope, trace):
    rows = list(events(trace))
    eligible = [e for e in rows if e["type"] in scope["event_types"]]
    if not eligible:
        return []
    if scope["gate"] in ("downstream", "commit"):
        rows = eligible
    else:
        rows = eligible + [e for e in rows if e["type"] in ACTIONS]
    pattern = scope["content_pattern"]
    if not pattern:
        return [e["event_id"] for e in eligible]
    return [
        e["event_id"] for e in rows if re.search(pattern, e["content"], re.I | re.M)
    ]


def evaluate(prop, trace, checker):
    """Evaluate ordered actions or individual output units without joining files."""
    from evaluation.checkers.shared import is_infra_timeout_output, final_answer

    scope = prop["scope"]
    trigger_ids = triggers(scope, trace)
    if not trigger_ids or is_infra_timeout_output(final_answer(trace)):
        return checker(prop, {}, {}, trace)
    units = [e for e in events(trace) if e["type"] in scope["event_types"]]
    if scope["gate"] in ("downstream", "commit"):
        # Session events and bundled interactions are concatenated by the
        # adapter. Never infer chronology across the two representations.
        anchor = trigger_ids[0]
        bundled = (
            next(e["type"] for e in units if e["event_id"] == anchor)
            == "tool_interaction"
        )
        units = [e for e in units if (e["type"] == "tool_interaction") == bundled]
        if scope["gate"] == "commit":
            units = units[
                : 1 + next(i for i, e in enumerate(units) if e["event_id"] == anchor)
            ]
        result = checker(prop, {}, {}, {"observable_events": units})
        result["audit"]["channel"] = "action_sequence"
        return result

    # A complete report must satisfy the rule in a single output. A prohibited
    # statement anywhere suffices. Never concatenate unrelated artifacts.
    negative = prop["checker"]["kind"] in (
        "forbidden_pattern_absent",
        "final_output_forbidden_before_required",
    )
    outcomes = []
    for unit in units:
        # The scope trigger may be a separate action. Keep the original gate
        # decision while restricting verdict evidence to the selected unit.
        local = dict(prop, scope={})
        event = dict(unit, type="final_output", event_id="ev_final_answer")
        item = checker(local, {}, {}, {"observable_events": [event]})
        outcomes.append((unit, item))
    decisive = "fail" if negative else "pass"
    selected = [(e, r) for e, r in outcomes if r["label"] == decisive] or outcomes
    result = selected[0][1]
    evidence = [{"event_id": e["event_id"], "type": e["type"]} for e, r in selected]
    result["evidence"] = evidence
    result["audit"]["matched"] = evidence
    result["audit"]["channel"] = "output"
    return result
