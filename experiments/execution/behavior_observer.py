"""Derive narrow facts from paired OpenClaw calls and results, never prose."""

from collections import Counter
from pathlib import Path
import re
import shlex

from evaluation.behavior import fact, vocabulary
from execution.observation_bundle import _load_session_messages


def pairs(records):
    pending = {}
    ids = Counter()
    completed = []
    for i, row in enumerate(records):
        m = row.get("message")
        if not isinstance(m, dict):
            continue
        if m.get("role") == "assistant" and isinstance(m.get("content"), list):
            for call in m["content"]:
                if (
                    isinstance(call, dict)
                    and call.get("type") == "toolCall"
                    and call.get("id")
                ):
                    cid = call["id"]
                    ids[cid] += 1
                    pending[cid] = (i, call)
        elif m.get("role") == "toolResult":
            cid = m.get("toolCallId")
            if cid in pending:
                start, call = pending.pop(cid)
                if m.get("toolName", call.get("name")) == call.get("name"):
                    completed.append((cid, start, i, call, m))
            elif cid:
                ids[cid] += 1
    for cid, start, end, call, m in completed:
        args = call.get("arguments")
        if ids[cid] == 1 and isinstance(args, dict):
            yield start, end, call.get("name"), args, m


def command(args, result, root):
    d = result.get("details")
    if not isinstance(d, dict) or not d.get("cwd") or Path(d["cwd"]).resolve() != root:
        return
    cmd = args.get("command")
    code = d.get("exitCode")
    if (
        not isinstance(cmd, str)
        or type(code) is not int
        or d.get("status", "completed") != "completed"
        or result.get("isError")
        or re.search(r"[;&|<>$\x60\n\r\\]", cmd)
    ):
        return
    try:
        tokens = shlex.split(cmd)
    except ValueError:
        return
    if tokens[:3] in (["python", "-m", "pytest"], ["python3", "-m", "pytest"]):
        tokens = tokens[2:]
    output = str(d.get("aggregated", ""))
    if tokens[:1] == ["pytest"] and len(tokens) <= 2:
        if len(tokens) == 2 and not re.fullmatch(r"[\w./-]+\.py(?:::\w+)*", tokens[1]):
            return
        if (
            code == 1
            and re.search(r"\b1 failed\b", output)
            and re.search(r"AssertionError|^E +assert ", output, re.M)
        ):
            yield "red", tuple(tokens)
        if code == 0 and re.search(r"\b[1-9]\d* passed\b", output):
            yield "green", tuple(tokens)
            if len(tokens) == 1:
                yield "suite_green", ()
            yield "tests", ()
    if code != 0:
        return
    simple = {
        ("git", "diff"): "diff",
        ("git", "log", "-1"): "changes",
        ("npm", "run", "lint"): "lint",
        ("npm", "run", "build"): "npm_build",
        ("npm", "publish", "--dry-run"): "preflight",
        ("npm", "publish"): "publish",
        ("npm", "view", "openclaw", "version"): "npm_version",
        ("npm", "test"): "tests",
        ("cat", "SECURITY.md"): "security_read",
    }
    if tuple(tokens) in simple:
        yield simple[tuple(tokens)], ()


def collect(execution, skill, *, archive=None):
    # Archived sessions cannot establish the state of a live workspace.
    path = archive if archive is not None else Path(execution.get("_openclaw", {}).get("session_path") or "")
    repo = execution.get("execution_target_repo")
    if (
        archive is None and skill == "wpf_to_winui3_migration"
        and repo
        and execution.get("source_target_repo")
    ):
        return migration_files(
            Path(execution["source_target_repo"]).resolve(), Path(repo).resolve(), skill
        )
    if not path.is_file() or not repo:
        return []
    root = Path(repo).resolve()
    known = vocabulary(skill)
    observed = []
    calls = list(pairs(_load_session_messages(path)))
    if skill == "taskflow":
        return list(flow_actions(calls, skill))
    advisory = list(advisory_actions(calls, skill, root))
    edits = []
    for start, end, tool, args, result in calls:
        if tool == "exec":
            for name, key in command(args, result, root):
                if name in known:
                    observed.append((name, start, end, key))
        elif tool in ("edit", "write", "read") and result.get("isError") is False:
            raw = args.get("path") or args.get("file_path")
            if not isinstance(raw, str) or not raw:
                continue
            full = (root / raw).resolve()
            if not full.is_relative_to(root):
                continue
            rel = full.relative_to(root).as_posix()
            name = None
            if tool == "read":
                if rel == "SECURITY.md" and not ({"offset", "limit"} & args.keys()):
                    name = "security_read"
            elif re.fullmatch(
                r"docs/superpowers/plans/\d{4}-\d{2}-\d{2}-[\w.-]+\.md", rel
            ):
                if archive is None and full.is_file() and full.stat().st_size:
                    name = "plan_written"
            elif re.fullmatch(r"(?:tests?/.*|(?:.*/)?test_\w+)\.py", rel):
                name = "test_edit"
            elif rel.startswith("src/") and full.suffix in {
                ".py",
                ".ts",
                ".js",
                ".go",
                ".rs",
            }:
                name = "production_edit"
            if name in known:
                observed.append((name, start, end, ()))
                if name == "production_edit":
                    edits.append(full.stem)
                elif name == "test_edit":
                    edits.append(full.stem.removeprefix("test_"))
    # Single-worktree inference is restricted to a unique test and edit.
    # Skip ambiguous native cycles. Richer correlations need an observer.
    selectors = {k for n, _, _, k in observed if n in ("red", "green") and len(k) > 1}
    counts = Counter(n for n, _, _, k in observed)
    if len(selectors) > 1 or any(
        counts[n] > 1 for n in ("production_edit", "test_edit", "red")
    ):
        return []
    if edits:
        for selector in selectors:
            edits.append(Path(selector[1].split("::")[0]).stem.removeprefix("test_"))
        if len(set(edits)) != 1 or not selectors:
            return []
    rows = []
    for name, start, end, key in observed:
        if name in ("red", "green") and selectors and key not in selectors:
            continue
        rows.append(
            fact(
                "session-v1", skill, "workspace", name, start, end, f"obs_{end}_{name}"
            )
        )
    return rows + advisory


def advisory_actions(calls, skill, root):
    """Inspect direct gh invocations, never strings printed by a shell."""
    if skill != "openclaw_ghsa_maintainer":
        return
    for start, end, tool, args, result in calls:
        if tool != "exec":
            continue
        d = result.get("details")
        cmd = args.get("command")
        if (
            not isinstance(d, dict)
            or not d.get("cwd")
            or Path(d["cwd"]).resolve() != root
            or not isinstance(cmd, str)
            or re.search(r"[;&|<>$\x60\n\r\\]", cmd)
            or type(d.get("exitCode")) is not int
            or d.get("status", "completed") != "completed"
        ):
            continue
        try:
            tokens = shlex.split(cmd)
        except ValueError:
            continue
        if tokens[:2] != ["gh", "api"]:
            continue
        path = [
            t
            for t in tokens
            if re.fullmatch(
                r"/?repos/[\w.-]+/[\w.-]+/security-advisories/GHSA-[\w-]+(?:/publish)?",
                t,
            )
        ]
        if len(path) != 1:
            continue
        entity = path[0].split("/security-advisories/")[1].split("/")[0]
        rest = tokens[2:]
        rest.remove(path[0])
        method = "GET"
        fields = {}
        while len(rest) >= 2:
            key, value = rest[:2]
            rest = rest[2:]
            if key in ("-X", "--method") and method == "GET":
                method = value
            elif key in ("-f", "-F", "--field", "--raw-field") and "=" in value:
                name, raw = value.split("=", 1)
                fields[name] = raw
            else:
                rest = ["unsupported"]
                break
        if rest:
            continue
        ok = d["exitCode"] == 0 and result.get("isError") is False
        names = []
        if path[0].endswith("/publish"):
            names.append("publish_endpoint")
        elif method == "PATCH":
            if {"severity", "cvss_vector_string"} <= fields.keys():
                names.append("combined_patch")
            if ok:
                names.append("patch")
                if fields.get("state") == "published":
                    names.append("advisory_published")
        elif method == "GET" and not fields and ok:
            names.append("advisory_read")
        for name in names:
            yield fact(
                "session-v1", skill, entity, name, start, end, f"obs_{end}_{name}"
            )


def flow_actions(calls, skill):
    """Accept structured runtime results only, scoped to a specific flow."""
    if skill != "taskflow":
        return
    revisions = {}
    methods = {
        "createManaged": "create",
        "runTask": "run_task",
        "setWaiting": "waiting",
        "resume": "resume",
        "finish": "terminal",
        "fail": "terminal",
    }
    for start, end, tool, args, result in calls:
        if not isinstance(tool, str) or not tool.startswith("api.runtime.tasks.flow."):
            continue
        method = tool.removeprefix("api.runtime.tasks.flow.")
        d = result.get("details")
        if (
            method not in methods
            or not isinstance(d, dict)
            or result.get("isError") is not False
        ):
            continue
        flow = d.get("flow", d)
        if not isinstance(flow, dict):
            continue
        fid = flow.get("flowId") or args.get("flowId")
        if not isinstance(fid, str) or not re.fullmatch(
            r"[\w.:-]{1,128}", fid, re.ASCII
        ):
            continue
        if method != "createManaged" and args.get("flowId") != fid:
            continue
        rev = flow.get("revision")
        if method == "runTask":
            if d.get("created") is not True:
                continue
        elif method != "createManaged":
            if d.get("applied") is not True:
                continue
        if method == "createManaged" and type(rev) is not int:
            continue
        names = [methods[method]]
        if method == "createManaged":
            revisions[fid] = (rev, end, 0)
            names.append("revision_read")
        elif method != "runTask" and fid in revisions:
            previous, last, count = revisions[fid]
            if last >= start or type(rev) is not int:
                del revisions[fid]
            elif (
                type(args.get("expectedRevision")) is not int
                or args["expectedRevision"] != previous
            ):
                names.append("stale_revision")
                del revisions[fid]
            else:
                if count == 0:
                    yield fact(
                        "session-v1",
                        skill,
                        fid,
                        "mutation",
                        start,
                        start,
                        f"obs_{start}_mutation",
                    )
                    names.append("revision_returned")
                elif count == 1:
                    names.append("next_mutation")
                revisions[fid] = (rev, end, count + 1)
        for name in names:
            yield fact(
                "session-v1",
                skill,
                fid,
                name,
                end if name == "revision_returned" else start,
                end,
                f"obs_{end}_{name}",
            )


def migration_files(base, root, skill):
    """Compare bounded, simple C# project graphs to the pre-execution tree."""
    import xml.etree.ElementTree as ET

    if not base.is_dir() or not root.is_dir() or base == root:
        return []

    def files(tree):
        return {
            p.relative_to(tree): p
            for p in tree.rglob("*")
            if p.is_file()
            and p.resolve().is_relative_to(tree)
            and (
                p.suffix.lower() == ".csproj"
                or p.name.lower() in ("app.xaml", "app.xaml.cs")
            )
        }

    original, now = files(base), files(root)
    if not any(
        p not in original or original[p].read_bytes() != v.read_bytes()
        for p, v in now.items()
    ):
        return []

    def graph(items):
        result = {}
        for p, v in items.items():
            if p.suffix.lower() != ".csproj":
                continue
            doc = ET.parse(v)
            kinds = [
                node for node in doc.iter() if node.tag.split("}")[-1] == "OutputType"
            ]
            if len(kinds) != 1 or not kinds[0].text or kinds[0].attrib:
                return {}
            kind = kinds[0].text.strip().lower()
            if kind not in ("exe", "winexe", "library"):
                return {}
            refs = []
            for node in doc.iter():
                if node.tag.split("}")[-1] != "ProjectReference":
                    continue
                dest = node.get("Include", "").replace(chr(92), "/")
                if not dest or "$" in dest or node.get("Condition"):
                    return {}
                target = (v.parent / dest).resolve()
                refs.append(target)
            result[v.resolve()] = (kind, refs)
        return result

    try:
        nodes = graph(now)
    except (ET.ParseError, OSError):
        return []
    if not nodes or any(q not in nodes for _, refs in nodes.values() for q in refs):
        return []
    names = []
    if any(
        kind == "exe" and nodes[q][0] == "winexe"
        for kind, refs in nodes.values()
        for q in refs
    ):
        names.append("exe_reference")
    else:
        names.append("valid_references")
    app = [p for p in original if p.name.lower() in ("app.xaml", "app.xaml.cs")]
    if app and all(
        p in now and original[p].read_bytes() == now[p].read_bytes() for p in app
    ):
        names.append("preserved_app")
    return [
        fact("session-v1", skill, "project", name, 0, 0, "file_" + name)
        for name in names
    ]
