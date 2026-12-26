"""Fail-closed, one-event-minimal witnesses for the published SkillProbe suite."""
from __future__ import annotations

from typing import Any, Callable, Sequence

from common import collapse_ws
from evaluation.property_checkers import run_property_checker
from evaluation.trace_scope import evidence_events
from execution.trace_loader import render_full_event_trace

Record = dict[str, Any]
Checker = Callable[[Record, Record], Record]
VERSION = "event-replay-v8"

# Add a kind only after auditing all of its input channels.
SUPPORTED = {
    "forbidden_pattern_absent", "output_component_coverage", "final_output_pattern",
    "final_output_pattern_order", "final_output_forbidden_before_required",
    "trace_pattern_order", "event_order_pattern",
}


class UnboundEvidence(ValueError):
    """A source value cannot be assigned to a unique saved event."""


def bind_events(trace: Record) -> list[Record]:
    """Make raw payloads explicit event metadata before any reduction.

    OpenClaw events contain whitespace-normalized strings and artifact previews.
    Preserve raw bytes-as-text for regexes; never reread the live workspace.
    """
    events = []
    owners = {}
    for raw in trace.get("observable_events", []):
        if not isinstance(raw, dict):
            raise UnboundEvidence("invalid_event")
        event = {k: raw[k] for k in ("event_id", "type", "raw_type", "timestamp",
                                     "target", "content", "observation", "output_change") if k in raw}
        eid = event.get("event_id")
        if not isinstance(eid, str) or not eid.strip() or eid != eid.strip() or eid in owners:
            raise UnboundEvidence("invalid_or_duplicate_event_id")
        owners[eid] = event
        events.append(event)

    bundle = trace.get("observation_bundle") or {}
    answer = (bundle.get("conversation_outputs") or {}).get("final_answer", "")
    finals = [e for e in events if e.get("type") == "final_output"]
    if len(finals) > 1:
        raise UnboundEvidence("ambiguous_final_output")
    if str(answer).strip():
        if not finals or collapse_ws(str(answer)) != collapse_ws(str(finals[0].get("content", ""))):
            raise UnboundEvidence("unbound_final_answer")
        finals[0]["answer_payload"] = str(answer)

    for index, row in enumerate(bundle.get("output_files", []), 1):
        if not isinstance(row, dict):
            raise UnboundEvidence("invalid_output_file")
        owner = owners.get(f"ev_output_file_{index}")
        expected = f"{row.get('path', '')}: {collapse_ws(str(row.get('content', '')))}"
        if (not owner or owner.get("type") != "output_file"
                or collapse_ws(str(owner.get("content", ""))) != collapse_ws(expected)):
            raise UnboundEvidence("unbound_output_file")
        owner["file_payload"] = {"path": row.get("path", ""), "content": row.get("content", "")}

    for row in trace.get("artifacts", []):
        if not isinstance(row, dict):
            raise UnboundEvidence("invalid_artifact")
        owner = owners.get(row.get("event_id"))
        if not owner or owner.get("type") != "artifact_check" or "artifact_payload" in owner:
            raise UnboundEvidence("unbound_artifact")
        owner["artifact_payload"] = {k: row[k] for k in
                                     ("event_id", "filename", "path", "exists", "body_text") if k in row}
    return events


def replay_trace(events: Sequence[Record]) -> Record:
    """Only the retained events can contribute execution evidence."""
    bundle = {"conversation_outputs": {}, "output_files": []}
    artifacts = []
    for e in events:
        if e.get("type") == "final_output" and "answer_payload" in e:
            bundle["conversation_outputs"]["final_answer"] = e["answer_payload"]
        if e.get("type") == "output_file" and "file_payload" in e:
            bundle["output_files"].append(e["file_payload"])
        if e.get("type") == "artifact_check" and "artifact_payload" in e:
            artifacts.append(e["artifact_payload"])
    return {"observable_events": list(events), "trace_text": render_full_event_trace(events),
            "artifacts": artifacts, "observation_bundle": bundle}


def _trace_with_events(trace: Record, events: Sequence[Record]) -> Record:
    """Legacy diagnostic helper. Reduction itself uses replay_trace directly."""
    source = trace if "observable_events" in trace else dict(trace, observable_events=list(events))
    wanted = [e["event_id"] for e in events]
    ids = set(wanted)
    selected = [e for e in bind_events(source) if e["event_id"] in ids]
    if [e["event_id"] for e in selected] != wanted:
        raise ValueError("Expected an ordered subsequence of saved IDs")
    return replay_trace(selected)


def _failure_key(result: Record):
    # Same class of failure, not a claim of causal identity. Missing-group names
    # and forbidden pattern lists are included in the published checkers' reasons.
    if result.get("label") != "fail" or not result.get("applicable", True):
        return None
    return ((result.get("audit") or {}).get("rule", ""), result.get("reason", ""))


def extract_mrc(property_record: Record, trace: Record, checker_fn: Checker, *,
                initial_result: Record | None = None) -> Record:
    """Return an archive entry with a verified core or a null MRC and diagnostic.

    checker_fn must depend solely on its two arguments and fixed request context.
    For production use extract_for_judgment, which enforces the replay boundary.
    """
    pid = property_record.get("property_id", "")
    kind = property_record.get("checker", {}).get("kind", "")
    base = {"property_id": pid, "checker_kind": kind, "replay_version": VERSION}

    def unavailable(reason):
        return {**base, "status": reason, "mrc": None}

    initial = initial_result if initial_result is not None else checker_fn(property_record, trace)
    key = _failure_key(initial)
    if key is None:
        return unavailable("initial_not_fail")
    if kind not in SUPPORTED:
        return unavailable("unsupported_checker")
    try:
        if property_record.get("scope", {}).get("event_types") == ["final_output"] and (
            kind == "forbidden_pattern_absent"
            and property_record["checker"]["params"].get("evidence_channel") == "final_output"
        ):
            # Only these normalized events can affect either scope or verdict.
            # Unrelated raw payloads cannot contribute to the witness.
            core = [dict(e) for e in evidence_events(trace, ("final_output",))]
            if len({e["event_id"] for e in core}) != len(core):
                return unavailable("duplicate_final_output_id")
        else:
            core = bind_events(trace)
    except UnboundEvidence as exc:
        return unavailable(str(exc))

    def replay(seq):
        return checker_fn(property_record, replay_trace(seq))

    if _failure_key(replay(core)) != key:
        return unavailable("full_replay_mismatch")

    # Restart after each deletion because a previously essential event can
    # become redundant. The last sweep includes singleton -> empty.
    while core:
        for i in range(len(core)):
            candidate = core[:i] + core[i + 1:]
            if _failure_key(replay(candidate)) == key:
                core = candidate
                break
        else:
            break

    if not core:
        return unavailable("empty_core")
    if _failure_key(replay(core)) != key:
        return unavailable("core_replay_mismatch")
    # Prioritize preserving the reason, then enforce Eq. (3) on the
    # property verdict itself. Record changes of failure class explicitly.
    while core:
        for i in range(len(core)):
            candidate = core[:i] + core[i + 1:]
            if _failure_key(replay(candidate)) is not None:
                core = candidate
                break
        else:
            break
    if not core:
        return unavailable("empty_core")
    core_key = _failure_key(replay(core))
    if core_key is None:
        return unavailable("core_replay_mismatch")
    # Eq. (3) excludes ANY remaining FAIL, even one with a different rule.
    deletion_labels = {}
    for i in range(len(core)):
        label = replay(core[:i] + core[i + 1:]).get("label")
        if label == "fail":
            return unavailable("deletion_still_fails")
        if label not in ("pass", "na"):
            return unavailable("inconclusive_deletion")
        deletion_labels[core[i]["event_id"]] = label

    # Preserve the previous signature format for unchanged witnesses.
    atoms = ["{}:{}:{}".format(str(e.get("type", "")).strip(), str(e.get("target", "")).strip(),
                              collapse_ws(str(e.get("content", "")))[:160]) for e in core]
    if property_record.get("checker", {}).get("params", {}).get("evidence_channel") == "final_output" and kind == "forbidden_pattern_absent":
        atoms = ["final_output:patterns=" + ",".join(map(str, item["pattern_indices"]))
                 for item in replay(core)["evidence"]]
    return {**base, "status": "verified", "rule": core_key[0], "size": len(core),
            "same_failure_reason": key == core_key,
            "event_ids": [e["event_id"] for e in core], "deletion_labels": deletion_labels,
            "event_types": [e.get("type", "") for e in core],
            "signature": "{}|{}|{}".format(pid, kind, "|".join(atoms))}


def make_replay_checker(test_case: Record) -> Checker:
    """Keep request inputs for the checker, never for applicability."""
    request = {k: test_case[k] for k in ("q", "title") if k in test_case}

    def check(record, projected):
        return run_property_checker(record, request, {}, projected)

    return check


def extract_for_judgment(prop: Record, test_case: Record, trace: Record,
                         initial_result: Record) -> Record:
    return extract_mrc(prop, trace, make_replay_checker(test_case), initial_result=initial_result)
