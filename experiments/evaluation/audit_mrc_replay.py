"""Read-only comparison against saved judgments. No agent, network or model calls."""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from evaluation.mrc import (SUPPORTED, VERSION, UnboundEvidence, _failure_key, bind_events,
                            extract_for_judgment, make_replay_checker, replay_trace)
from evaluation.property_checkers import run_property_checker


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def assess_old(old, prop, trace, check, key):
    if old is None:
        return "absent"
    if prop["checker"]["kind"] not in SUPPORTED:
        return "unsupported_checker"
    try:
        events = bind_events(trace)
    except UnboundEvidence as exc:
        return str(exc)
    if _failure_key(check(prop, replay_trace(events))) != key:
        return "full_replay_mismatch"
    ids = old.get("event_ids")
    if not isinstance(ids, list) or not ids:
        return "empty_or_invalid"
    core = [e for e in events if e["event_id"] in ids]
    if [e["event_id"] for e in core] != ids:
        return "invalid_subsequence"
    result = check(prop, replay_trace(core))
    if result.get("label") != "fail":
        return "does_not_fail"
    if _failure_key(result) != key:
        return "different_failure"
    for i in range(len(core)):
        if check(prop, replay_trace(core[:i] + core[i+1:])).get("label") not in ("pass", "na"):
            return "not_verified_minimal"
    return "verified"


def audit(properties, method_dir):
    props = {p["property_id"]: p for p in read(properties)["properties"]}
    paths = sorted((method_dir / "judgments").glob("*.json"))
    if not paths:
        raise ValueError("No judgments/*.json in the specified method directory")
    rows, issues = [], []
    checked = 0
    changed_old_signatures = set()
    for path in paths:
        case = path.stem
        try:
            judgment = read(path)
            request, execution, trace = (read(method_dir / sub / path.name)
                                         for sub in ("tests", "executions", "traces"))
            if any(d.get("test_id") not in (None, "", case) for d in (request, execution, trace, judgment)):
                raise ValueError("test_id_mismatch")
            if not judgment.get("items"):
                raise ValueError("no_judgment_items")
            check = make_replay_checker(request)
            stored = judgment.get("mrcs", [])
            old_by_id = {m["property_id"]: m for m in stored}
            fail_ids = {item["property_id"] for item in judgment["items"] if item["label"] == "fail"}
            if len(stored) != len(old_by_id) or set(old_by_id) - fail_ids:
                raise ValueError("duplicate_or_orphan_mrc")
            for item in judgment["items"]:
                pid = item["property_id"]
                prop = props[pid]
                fresh = run_property_checker(prop, request, execution, trace)
                checked += 1
                if (item["label"] != fresh["label"] or _failure_key(item) != _failure_key(fresh)
                        or item.get("applicable", True) != fresh.get("applicable", True)):
                    issues.append(dict(test_id=case, property_id=pid, issue="verdict_or_reason_drift"))
                    continue
                if item["label"] != "fail":
                    continue
                old = old_by_id.get(pid)
                new = extract_for_judgment(prop, request, trace, fresh)
                if old and old.get("signature") and old["signature"] != new.get("signature"):
                    changed_old_signatures.add(old["signature"])
                rows.append(dict(test_id=case, property_id=pid, kind=prop["checker"]["kind"],
                                 old=assess_old(old, prop, trace, check, _failure_key(fresh)),
                                 new=new["status"],
                                 pass_deletions=list(new.get("deletion_labels", {}).values()).count("pass"),
                                 na_deletions=list(new.get("deletion_labels", {}).values()).count("na"),
                                 ids_changed=(old or {}).get("event_ids") != new.get("event_ids"),
                                 signature_changed=(old or {}).get("signature") != new.get("signature")))
        except (OSError, ValueError, TypeError, AttributeError, KeyError) as exc:
            issues.append(dict(test_id=case, issue=type(exc).__name__,
                               detail=str(exc) if type(exc) is ValueError else "check inputs"))
    # Matches are leads for a chronological comparison. Duplicates, added
    # signatures and missing logs can make this an imperfect proxy for impact.
    schedulers = sorted((method_dir / "generation").glob("*_scheduler.json"))
    matches = []
    for scheduler in schedulers:
        try:
            seen = read(scheduler)["prompt_seen_mrcs"]
            if not isinstance(seen, list):
                raise TypeError
            if changed_old_signatures.intersection(seen):
                matches.append(scheduler.name)
        except (OSError, ValueError, TypeError, KeyError):
            issues.append(dict(scheduler=scheduler.name, issue="invalid_or_missing_prompt_history"))
    return dict(version=VERSION, scheduler_files=len(schedulers), scheduler_matches=matches,
                judgments=len(paths), checked_items=checked,
                comparable_failures=len(rows), issues=issues,
                old_counts=dict(Counter(r["old"] for r in rows)),
                new_counts=dict(Counter(r["new"] for r in rows)),
                signature_changes=sum(r["signature_changed"] for r in rows),
                event_id_changes=sum(r["ids_changed"] for r in rows), rows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--properties", required=True, type=Path)
    parser.add_argument("--method-dir", required=True, type=Path)
    args = parser.parse_args()
    report = audit(args.properties, args.method_dir)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    sys.exit(2 if report["issues"] else 0)
