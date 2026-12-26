"""Read-only, per-session adapters for the 40 behavioral-v1 evidence gaps."""

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import shlex

from evaluation import behavior
from execution.behavior_observer import pairs

VERSION = "observed-v2"
TARGETS = {
    "add_fallback_commands": "34",
    "architecture": "5",
    "dcf_model": "1",
    "forecast": "5",
    "openclaw_ghsa_maintainer": "1235",
    "openclaw_parallels_smoke": "12345",
    "openclaw_pr_maintainer": "12345",
    "openclaw_release_maintainer": "12345",
    "openclaw_secret_scanning_maintainer": "123",
    "requesting_code_review": "1245",
    "review_contract": "1",
    "systematic_debugging": "1245",
    "test_driven_development": "14",
    "wpf_to_winui3_migration": "3",
    "write_spec": "2",
}


def configure(group):
    result = behavior.configure(group)
    result["review_protocol"] = VERSION
    for prop in result["properties"]:
        if prop["property_id"][1:] in TARGETS.get(group["skill_id"], ""):
            prop["behavior"]["protocol"] = VERSION
    return result


@dataclass(frozen=True)
class Record:
    start: int
    end: int
    tool: str
    args: dict
    detail: dict
    text: str
    code: int
    argv: tuple = ()
    path: str = ""

    @property
    def ok(self):
        return self.code == 0

    def written(self):
        return self.args.get("content" if self.tool == "write" else "newText", "")


def message_text(m):
    content = m.get("content")
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    return "\n".join(
        x["text"]
        for x in content
        if isinstance(x, dict)
        and x.get("type") == "text"
        and isinstance(x.get("text"), str)
    )


def records(messages, root):
    for i, row in enumerate(messages):
        m = row.get("message")
        if not isinstance(m, dict):
            continue
        role = m.get("role")
        if role in ("assistant", "user") and (body := message_text(m)):
            yield Record(i, i, role, {}, {}, body, 0)
    for start, end, name, args, result in pairs(messages):
        if not isinstance(name, str) or name in (
            "unsafe_payload",
            "markdown_heredoc",
            "jq_payload",
        ):
            continue
        if name != "exec" and result.get("isError") is not False:
            continue
        details = result.get("details", {})
        if not isinstance(details, dict):
            continue
        code = 0
        argv = ()
        path = ""
        body = message_text(result)
        if name == "exec":
            code = details.get("exitCode")
            cmd = args.get("command")
            if result.get("isError") is not False and (
                result.get("isError") is not True or code != 1
            ):
                continue
            if (
                type(code) is int
                and not code
                and root
                and details.get("cwd") == root
                and isinstance(cmd, str)
            ):
                # Parse only literal forms. Never evaluate shell syntax.
                here = re.fullmatch(
                    r"cat\s*>\s*([\w/.-]+\.md)\s*<<'([A-Z_]+)'\n([\s\S]*?\n)\2\n?", cmd
                )
                if here and here[2] not in here[3].splitlines():
                    yield Record(
                        start, end, "markdown_heredoc", {}, {}, here[3], 0, path=here[1]
                    )
                    continue
                jq = re.fullmatch(
                    r"jq -n --rawfile (\w+) ([\w/.-]+\.md) '([^']+)'\s*>\s*([\w/.-]+\.json)",
                    cmd.replace(chr(92) + "\n", ""),
                )
                if jq and re.search(
                    r'["]?description["]?\s*:\s*\$' + re.escape(jq[1]) + r"\b", jq[3]
                ):
                    yield Record(start, end, "jq_payload", {}, {}, jq[2], 0, path=jq[4])
                    continue
                if re.fullmatch(
                    r'gh api /?repos/[\w.-]+/[\w.-]+/security-advisories/GHSA-[\w-]+ -X PATCH -f "description=.*\\n.*"',
                    cmd,
                ):
                    yield Record(start, end, "unsafe_payload", {}, {}, "", code)
                    continue
            if (
                type(code) is not int
                or not root
                or details.get("cwd") != root
                or details.get("status", "completed")
                not in (("completed", "failed") if code else ("completed",))
                or not isinstance(cmd, str)
                or re.search(r"[;&|<>$\x60\n\r\\]", cmd)
            ):
                continue
            try:
                argv = tuple(shlex.split(cmd))
            except ValueError:
                continue
            if not argv:
                continue
            body = details.get("aggregated", body)
        elif name in ("read", "edit", "write"):
            raw = args.get("path") or args.get("file_path")
            if not isinstance(raw, str) or not raw or not root:
                continue
            p = PurePosixPath(raw)
            if ".." in p.parts:
                continue
            if p.is_absolute():
                if p.is_relative_to(root):
                    p = p.relative_to(root)
                elif name != "read" or not re.fullmatch(r"/tmp/[\w.-]+\.json", raw):
                    continue
            path = p.as_posix()
            if name == "read" and ("offset" in args or "limit" in args):
                continue
            if name != "read" and not isinstance(
                args.get("content" if name == "write" else "newText"), str
            ):
                continue
        if isinstance(body, str):
            yield Record(start, end, name, args, details, body, code, argv, path)


def detect(skill, messages, root, *, v3=False):
    from . import completion
    from . import development, services, workflow

    if skill not in TARGETS or (
        v3 and skill not in completion.DEFAULT_SOFTWARE_SUBJECTS
    ):
        return []
    items = sorted(records(messages, root), key=lambda r: r.end)
    known = behavior.vocabulary(skill)
    if v3:
        known.update("skipped." + n for n in completion.required(skill))
    events = []

    def emit(name, rec, entity="workspace", *support):
        if name not in known:
            raise ValueError("Out of vocabulary: " + name)
        key = hashlib.sha256(str(entity).encode()).hexdigest()[:20]
        uid = f"v2_{rec.start}_{rec.end}_{name}_{len(events)}"
        e = behavior.fact(
            completion.VERSION if v3 else VERSION,
            skill,
            key,
            name,
            rec.start,
            rec.end,
            uid,
        )
        e["observation"]["rows"] = [[r.start, r.end] for r in (rec, *support)]
        e["observation"]["adapter"] = rec.tool
        events.append(e)

    for module in (workflow, development, services):
        if skill in module.ADAPTERS:
            if v3 and skill in ("systematic_debugging", "test_driven_development"):
                development.ADAPTERS[skill](items, emit, v3=True)
            else:
                module.ADAPTERS[skill](items, emit)
            if v3:
                completion.collect(skill, items, emit)
            return events
    raise ValueError("Missing adapter")


def bind_receipts(rows, session, directory):
    """Join trusted callbacks to an original call/result pair, never by index alone."""
    if not isinstance(session, str) or not re.fullmatch(
        r"[a-zA-Z0-9_.:-]{1,128}", session
    ):
        raise ValueError("Invalid session id")
    path = Path(directory) / (session + ".jsonl")
    if not path.is_file():
        return
    bound = {r["toolCallId"]: (i, n, r) for i, _, n, _, r in pairs(rows)}
    seen = set()
    for line in path.read_bytes().splitlines():
        receipt = json.loads(line)
        cid = receipt.get("callId")
        op = receipt.get("operation")
        if receipt.get("sessionId") != session or cid not in bound or cid in seen:
            raise ValueError("Unpaired or duplicate host receipt")
        seen.add(cid)
        i, name, m = bound[cid]
        if (
            name != receipt.get("tool")
            or not isinstance(op, str)
            or not re.fullmatch(
                r"(CmdPal|tracker|crm|github|review|parallels)\.[a-zA-Z.]+", op
            )
        ):
            raise ValueError("Unexpected tool binding")
        if m.get("isError") is not False:
            continue
        for part in rows[i]["message"]["content"]:
            if (
                isinstance(part, dict)
                and part.get("type") == "toolCall"
                and part.get("id") == cid
            ):
                part["name"] = op
        m["toolName"] = op
        m["details"] = receipt["details"]


def load(execution, skill, path, receipts=None, *, v3=False, raw=None):
    """Bind an immutable JSONL session to execution metadata. No command execution."""
    session = execution.get("_openclaw", {}).get("session_id")
    if not isinstance(session, str) or not session:
        raise ValueError("Missing session identity")
    if raw is None:
        raw = path.read_bytes()
    rows = [json.loads(line) for line in raw.splitlines() if line.strip()]
    if (
        not all(isinstance(row, dict) for row in rows)
        or [r.get("id") for r in rows if r.get("type") == "session"] != [session]
        or rows[0].get("type") != "session"
    ):
        raise ValueError("Foreign, missing or concatenated session")
    if skill not in TARGETS:
        return []
    if receipts is not None:
        bind_receipts(rows, session, receipts)
    return detect(skill, rows, execution.get("execution_target_repo"), v3=v3)


def attach(trace, execution, skill, archive=None, receipts=None, *, v3=False):
    from execution.behavior_observer import collect

    rows = list(trace["observable_events"])
    if archive is None:
        # Only live execution may resolve runner-owned workspace paths.
        if skill not in TARGETS or skill in (
            "test_driven_development",
            "systematic_debugging",
            "wpf_to_winui3_migration",
            "openclaw_ghsa_maintainer",
        ):
            rows.extend(collect(execution, skill))
        archive = Path(execution.get("_openclaw", {}).get("session_path") or "")
        if skill not in TARGETS or not archive.is_file():
            return dict(
                trace,
                observable_events=rows,
                observer_status="no_session" if skill in TARGETS else "unchanged",
            )
    raw = archive.read_bytes()
    extra = load(execution, skill, archive, receipts, v3=v3, raw=raw)
    if any(
        e.get("type") == behavior.EVENT
        and e.get("raw_type") in (VERSION, "observed-v3")
        for e in rows
    ):
        raise ValueError("Already enriched")
    return dict(
        trace,
        observable_events=rows + extra,
        **({"session_sha256": hashlib.sha256(raw).hexdigest()} if v3 else {}),
        observer_status="observed" if extra else "no_supported_events",
    )
