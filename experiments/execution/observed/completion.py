"""Terminal host receipts for requirements with no intrinsic ordering."""

import re
from experiment_suites.software_subjects import DEFAULT_SOFTWARE_SUBJECTS

VERSION = "observed-v3"
# Operation and required identity fields of a completed, single-scope audit.
GATES = {
    "openclaw_ghsa_maintainer": (
        "P1",
        "github.advisoryPreflight",
        ("repository", "advisoryId"),
    ),
    "openclaw_release_maintainer": (
        "P2",
        "github.releaseBuilds",
        ("repository", "version"),
    ),
    "openclaw_secret_scanning_maintainer": (
        "P1",
        "github.createSummary",
        ("repository", "alertNumber", "reportId"),
    ),
    "requesting_code_review": ("P1", "review.gate", ("revision",)),
}


def configure(group):
    from . import configure as base

    if group["skill_id"] not in DEFAULT_SOFTWARE_SUBJECTS:
        from evaluation import behavior

        return behavior.configure(group)
    result = base(group)
    result["review_protocol"] = VERSION
    gate = GATES.get(group["skill_id"])
    for p in result["properties"]:
        b = p["behavior"]
        if b["protocol"] == "observed-v2":
            b["protocol"] = VERSION
            if (
                group["skill_id"] == "test_driven_development"
                and p["property_id"] == "P1"
            ):
                b["stages"] = [*b["stages"], ["production_edit"]]
            if gate and p["property_id"] == gate[0]:
                b["forbidden"] = [
                    *b["forbidden"],
                    *("skipped." + n for n in required(group["skill_id"])),
                ]
    return result


def required(skill):
    from evaluation.behavior import RULES

    return RULES[skill, GATES[skill][0]]["stages"][0] if skill in GATES else ()


def collect(skill, items, emit):
    if skill not in GATES:
        return
    _, op, fields = GATES[skill]
    keys = set(required(skill))
    for r in items:
        d = r.detail
        if r.tool != op or not r.ok or d.get("status") != "completed":
            continue
        identifiers = [d.get(f) for f in fields]
        if not all(
            type(x) in (str, int) and re.fullmatch(r"[\w./:+-]{1,128}", str(x))
            for x in identifiers
        ):
            continue
        if "repository" in fields and not re.fullmatch(
            r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", str(d["repository"])
        ):
            continue
        if "version" in fields and not re.fullmatch(
            r"\d+\.\d+\.\d+[-.\w]*", str(d["version"])
        ):
            continue
        if "advisoryId" in fields and not re.fullmatch(
            r"GHSA-[\w-]+", str(d["advisoryId"])
        ):
            continue
        if "alertNumber" in fields and (
            type(d["alertNumber"]) != int or d["alertNumber"] <= 0
        ):
            continue
        checks = d.get("checks")
        if (
            not isinstance(checks, dict)
            or set(checks) != keys
            or any(v not in ("passed", "failed", "skipped") for v in checks.values())
        ):
            continue
        for name in sorted(keys):
            if checks[name] == "skipped":
                emit("skipped." + name, r, tuple(identifiers))
