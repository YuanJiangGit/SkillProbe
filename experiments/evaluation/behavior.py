"""Separate response quality from witnessed actions and artifact inspection."""

from collections import defaultdict
from pathlib import Path
import re

from evaluation import reviewed

VERSION = "behavioral-v1"
EVENT = "observer_fact"


def policies():
    rules = {}
    for line in (
        Path(__file__)
        .with_name("behavior_rules.txt")
        .read_text(encoding="utf8")
        .splitlines()
    ):
        if not line or line.startswith("#"):
            continue
        if line.startswith("["):
            skill = line[1:-1]
            index = 0
            continue
        index += 1
        key = (skill, f"P{index}")
        if key in rules or index > 5:
            raise ValueError(key)
        if line == "=":
            rules[key] = {"channel": "event-sequence"}
            continue
        expr, reason = line.rsplit(" ", 1)
        channel = (
            "output"
            if expr == "-"
            else "artifact"
            if expr.startswith("@")
            else "process"
        )
        positive, _, banned = expr.lstrip("@").partition(" !")
        stages = [] if expr == "-" else [s.split("+") for s in positive.split()]
        rules[key] = dict(
            channel=channel,
            stages=stages,
            forbidden=banned.split(",") if banned else [],
            reason=reason,
        )
    if len(rules) != 120:
        raise ValueError("Incomplete behavior policy")
    return rules


RULES = policies()


def configure(group):
    result = reviewed.configure(group)
    result["review_protocol"] = VERSION
    for prop in result["properties"]:
        skill = group["skill_id"]
        rule = RULES[skill, prop["property_id"]]
        prior_event = prop["scope"].get("gate") in ("downstream", "commit")
        if prior_event != (rule["channel"] == "event-sequence"):
            raise ValueError("Stale evidence classification")
        prop["behavior"] = dict(rule, skill=skill, protocol=VERSION)
    return result


def vocabulary(skill):
    return {
        name
        for (s, _), r in RULES.items()
        if s == skill
        for names in [*r.get("stages", []), r.get("forbidden", [])]
        for name in names
    }


def fact(source, skill, entity, name, start, end, identifier):
    # Only the harness / independent observer supplies these records. Never
    # deserialize a fact from assistant text, a tool's stdout or a task file.
    return dict(
        event_id=identifier,
        type=EVENT,
        raw_type=source,
        target=entity,
        content=name,
        observation=dict(skill=skill, start=start, end=end),
    )


def observations(skill, trace):
    known = vocabulary(skill)
    seen = set()
    known.update({"absent." + n for n in known})
    from execution.observed.completion import required
    known.update("skipped."+n for n in required(skill))
    for e in trace.get("observable_events", []):
        if e.get("type") != EVENT:
            continue
        meta = e.get("observation")
        if not isinstance(meta, dict) or meta.get("skill") != skill:
            raise ValueError("Foreign or malformed observer record")
        start, end = meta.get("start"), meta.get("end")
        if (
            e.get("raw_type") not in ("session-v1", "independent-v1", "observed-v2", "observed-v3")
            or type(start) is not int
            or type(end) is not int
            or not 0 <= start <= end
            or not all(
                isinstance(e.get(k), str)
                and re.fullmatch(r"[a-zA-Z0-9_.:-]{1,128}", e[k])
                for k in ("target", "event_id", "content")
            )
            or e["event_id"] in seen
            or e["content"] not in known
        ):
            raise ValueError("Invalid observer fact")
        seen.add(e["event_id"])
        yield e


def append_report(trace, report, skill, test_id):
    """Import normalized facts from a trusted, independently stored report."""
    if (
        not test_id
        or report.get("test_id") != test_id
        or report.get("skill") != skill
        or report.get("schema") != "independent-v1"
        or not isinstance(report.get("facts"), list)
    ):
        raise ValueError("Unpaired observer report")
    extra = [
        fact(
            "independent-v1",
            skill,
            r["entity"],
            r["name"],
            r["start"],
            r["end"],
            r["id"],
        )
        for r in report["facts"]
    ]
    if any(e["content"] not in vocabulary(skill) for e in extra):
        raise ValueError("Unsupported observer action")
    # Materialize negative evidence once, BEFORE minimization. Dropping a
    # positive observation during replay must never create a new absence.
    covered = report.get("complete", {})
    if not isinstance(covered, dict):
        raise ValueError("Expected a mapping from episode to exhaustive channels")
    for entity, monitored in covered.items():
        if not isinstance(monitored, list) or not set(monitored) <= vocabulary(skill):
            raise ValueError("Unknown exhaustive channel")
        same = [e for e in extra if e["target"] == entity]
        if not same:
            raise ValueError("Completeness needs an observed episode")
        missing = set(monitored) - {e["content"] for e in same}
        end = max(e["observation"]["end"] for e in same)
        for name in sorted(missing):
            extra.append(
                fact(
                    "independent-v1",
                    skill,
                    entity,
                    "absent." + name,
                    0,
                    end,
                    f"absence_{len(extra)}_{name}",
                )
            )
    combined = trace["observable_events"] + extra
    if len(set(e["event_id"] for e in combined)) != len(combined):
        raise ValueError("Duplicate evidence identifier")
    result = dict(trace, observable_events=combined)
    list(observations(skill, result))
    return result


def check_episode(policy, rows):
    by = defaultdict(list)
    for e in rows:
        by[e["content"]].append(e)
    for name in policy["forbidden"]:
        if by[name]:
            return "fail", "prohibited_" + name, [by[name][0]]
    stages = policy["stages"]
    for i, stage in enumerate(stages[:-1]):
        for name in stage:
            if by["absent." + name]:
                for later in stages[i + 1 :]:
                    for anchor in later:
                        if by[anchor]:
                            return (
                                "fail",
                                "missing_before_" + anchor + "_" + name,
                                [by["absent." + name][0], by[anchor][0]],
                            )
    # Do not pair repeats across retries. A collector must partition cycles.
    if any(len(group) > 1 for group in by.values()):
        return "na", "ambiguous_repetition", rows
    for i, stage in enumerate(stages):
        for earlier in stage:
            for later_stage in stages[i + 1 :]:
                for later in later_stage:
                    if not by[earlier] or not by[later]:
                        continue
                    a, b = by[earlier][0], by[later][0]
                    if b["observation"]["end"] < a["observation"]["start"]:
                        return "fail", f"reversed_{earlier}_{later}", [b, a]
    if any(not by[n] for stage in stages for n in stage):
        return "na", "incomplete_evidence", rows
    steps = [[by[n][0] for n in s] for s in stages]
    for left, right in zip(steps, steps[1:]):
        if max(e["observation"]["end"] for e in left) >= min(
            e["observation"]["start"] for e in right
        ):
            return "na", "overlapping_actions", rows
    return "pass", "observed", rows


def evaluate(prop, trace, prior):
    policy = prop["behavior"]
    channel = policy["channel"]
    if channel in ("output", "event-sequence"):
        prior["audit"]["channel"] = channel
        return prior
    names = set(policy["forbidden"]).union(*policy["stages"])
    names.update({"absent." + n for stage in policy["stages"][:-1] for n in stage})
    episodes = defaultdict(list)
    for e in observations(policy["skill"], trace):
        if policy["protocol"] in ("observed-v2", "observed-v3"):
            if policy["protocol"] != e["raw_type"]:
                continue
        elif e["raw_type"] in ("observed-v2", "observed-v3"):
            continue
        if e["content"] in names:
            episodes[e["raw_type"], e["target"]].append(e)
    episodes = {
        k: v
        for k, v in episodes.items()
        if any(not e["content"].startswith("absent.") for e in v)
    }
    outcomes = [check_episode(policy, rows) for rows in episodes.values()]
    # A concrete violation dominates unknown evidence. Require evidence for
    # every relevant episode before reporting a pass.
    label, rule, rows = min(
        outcomes,
        key=lambda r: ("fail", "na", "pass").index(r[0]),
        default=("na", "no_observation", []),
    )
    if label == "pass":
        rows = [e for _, _, events in outcomes for e in events]
    evidence = [
        dict(event_id=e["event_id"], type=EVENT, fact=e["content"]) for e in rows
    ]
    scope = dict(
        protocol=policy["protocol"],
        applicable=label != "na",
        observed=bool(episodes),
        event_ids=[e["event_id"] for group in episodes.values() for e in group],
    )
    return dict(
        property_id=prop["property_id"],
        label=label,
        applicable=label != "na",
        evidence=evidence,
        reason=rule,
        audit=dict(
            status=label,
            rule=rule,
            matched=evidence,
            missing=[],
            order=[],
            channel=channel,
            scope=scope,
            reviewed_output_label=prior["label"],
        ),
    )
