"""Independent, conservative process diagnostics. Never part of a verdict."""

import re

# Compare positions inside ONE chronological source only. A final response,
# headings or merged event groups cannot establish these action pairs.
COMMANDS = {
    "requesting_code_review": ("diff_before_commit", r"git diff\b", r"git commit\b"),
    "openclaw_release_maintainer": (
        "npm_preflight_before_publish",
        r"npm publish\b.*--dry-run\b",
        r"npm publish\b(?!.*--dry-run)",
    ),
    "openclaw_parallels_smoke": (
        "install_before_update",
        r"npm (?:i|install)\b.*openclaw",
        r"openclaw update(?:$| --(?!status))",
    ),
}


def inspect_process(skill, trace):
    """Return a narrow observation, including supporting IDs, or unknown."""
    tests = skill in {"test_driven_development", "systematic_debugging"}
    if not tests and skill not in COMMANDS:
        return None
    name = "same_test_command_nonzero_then_zero" if tests else COMMANDS[skill][0]
    seen = {}
    for event in trace.get("observable_events", []):
        if event.get("type") != ("test_run" if tests else "tool_interaction"):
            continue
        match = re.fullmatch(
            r"(?:tool_call_id=\S+ )?command=(.*?) exit_code=(-?\d+) output=.*",
            event.get("content", ""),
            re.S,
        )
        if not match or not event.get("event_id"):
            continue
        cmd, code = match.groups()
        if not cmd or any(c in cmd for c in ";&|\n"):
            continue
        if tests:
            key = cmd
            before = code != "0"
            after = code == "0"
        else:
            if code != "0":
                continue
            key = name
            before = re.match(COMMANDS[skill][1], cmd)
            after = re.match(COMMANDS[skill][2], cmd)
        if before or after:
            pair = seen.setdefault(key, {})
            pair.setdefault("before" if before else "after", event["event_id"])
            if len(pair) == 2:
                return {
                    "observation": name,
                    "order": list(pair),
                    "event_ids": list(pair.values()),
                }
    return {"observation": name, "order": None, "event_ids": []}
