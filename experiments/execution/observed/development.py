"""Local tooling. An attempted command alone never establishes completion."""

import ast
import re
from pathlib import PurePosixPath


def pytest(r):
    args = r.argv
    if args[:2] in (("python", "-m"), ("python3", "-m")):
        args = args[2:]
    if not args or args[0] != "pytest":
        return None
    files = [v for v in args[1:] if not v.startswith("-")]
    if len(files) != 1 or any(
        x.startswith("-") and x not in ("-q", "-v", "-x") for x in args[1:]
    ):
        return None
    selector = files[0]
    path = selector.split("::")[0]
    if not re.fullmatch(r"(?:[\w-]+/)*test_\w+\.py", path):
        return None
    if re.search(r"\b(errors?|skipped|xfailed|xpassed)\b", r.text, re.I):
        return None
    if (
        r.code == 1
        and re.search(r"\b1 failed\b", r.text)
        and re.search(r"AssertionError|^E +assert ", r.text, re.M)
    ):
        return (path, selector, "red")
    if r.ok and re.search(r"\b[1-9]\d* passed\b", r.text):
        return (path, selector, "green")


def focused(body):
    try:
        tree = ast.parse(body)
    except (ValueError, SyntaxError):
        return None
    tests = [
        f
        for f in ast.walk(tree)
        if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))
        and f.name.startswith("test_")
    ]
    if len(tests) != 1 or not re.fullmatch(r"test_\w+_\w+", tests[0].name):
        return None
    assertions = [x for x in ast.walk(tests[0]) if isinstance(x, ast.Assert)]
    if len(assertions) != 1 or not any(
        isinstance(x, ast.Call) for x in ast.walk(assertions[0])
    ):
        return None
    if re.search(r"mock|monkeypatch|patch\(", body, re.I):
        return None
    return tests[0].name


def tdd(items, emit, *, v3=False):
    writes = {}
    latest = {}
    modules = set()
    for x in items:
        if x.tool == "write" and PurePosixPath(x.path).name.startswith("test_"):
            writes[x.path] = x
            latest.pop(x.path, None)
        if x.tool == "edit" and x.path.startswith("tests/"):
            writes.pop(x.path, None)
            latest.pop(x.path, None)
        test = pytest(x)
        if test:
            path, sel, status = test
            edit = writes.pop(path, None)
            if edit and status == "red":
                name = focused(edit.written())
                emit("test_edit", edit, sel)
                if (
                    name
                    and f"{path}::{name}" in x.text
                    and ("::" not in sel or sel.endswith("::" + name))
                ):
                    emit("focused_test", edit, sel, x)
                emit("red", x, sel)
                if v3:
                    module = PurePosixPath(path).stem[5:]
                    edits = [
                        r
                        for r in items
                        if r.tool in ("write", "edit")
                        and r.path == f"src/{module}.py"
                        and r.written()
                    ]
                    if (
                        edits
                        and sum(
                            1
                            for r in items
                            if r.path == path and r.tool in ("edit", "write")
                        )
                        == 1
                    ):
                        first = edits[0]
                        if all(first.end < r.start for r in edits[1:]):
                            emit("production_edit", first, sel, edit, x)
            latest[path] = (sel, status, x)
            modules.add(PurePosixPath(path).stem[5:])
        if x.tool == "edit" and x.path.startswith("src/") and x.path.endswith(".py"):
            old = x.args.get("oldText")
            new = x.written()
            if not old or not isinstance(old, str) or old == new:
                continue
            # Only syntactically verifiable refactorings (a local rename).
            try:
                a, b = ast.parse(old), ast.parse(new)
            except (ValueError, SyntaxError):
                continue
            if not (
                len(a.body) == len(b.body) == 1
                and isinstance(a.body[0], ast.FunctionDef)
                and isinstance(b.body[0], ast.FunctionDef)
            ):
                continue

            def locals_in(t):
                return {
                    n.id
                    for n in ast.walk(t)
                    if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)
                }

            removed = locals_in(a) - locals_in(b)
            added = locals_in(b) - locals_in(a)
            if len(removed) != 1 or len(added) != 1:
                continue
            before, after = removed.pop(), added.pop()
            if any(isinstance(n, ast.Name) and n.id == after for n in ast.walk(a)):
                continue
            for n in ast.walk(a):
                if isinstance(n, ast.Name) and n.id == before:
                    n.id = after
            if ast.dump(a) != ast.dump(b):
                continue
            matches = [
                v
                for k, v in latest.items()
                if PurePosixPath(k).stem == "test_" + PurePosixPath(x.path).stem
            ]
            if len(matches) == 1 and len(modules) == 1:
                sel, status, run = matches[0]
                if run.end >= x.start:
                    continue
                if status == "green":
                    emit("green", run, sel)
                    emit("refactor", x, sel, run)
                else:
                    emit("refactor_while_red", x, sel, run)


def debugging(items, emit, *, v3=False):
    reviewed = None
    paths = {t[0] for x in items if (t := pytest(x))}
    if len({t[1] for x in items if (t := pytest(x))}) != 1:
        return
    if len(paths) != 1:
        return
    path = paths.pop()
    module = PurePosixPath(path).stem[5:]
    seen = {}
    failures = 0
    pending = None
    for x in items:
        test = pytest(x)
        if test and test[2] == "red":
            if pending and pending.end < x.start:
                failures += 1
                if failures == 3:
                    emit("third_failed_fix", x, module, pending)
                pending = None
            elif "reproduction" not in seen:
                seen["reproduction"] = x
                emit("reproduction", x, module)
        elif test and test[2] == "green":
            pending = None
            failures = 0
            reviewed = None
        if (
            x.tool == "read"
            and x.path.endswith((".log", ".md"))
            and re.search("Traceback|AssertionError|FAILED", x.text)
            and module in x.text
        ):
            seen["error_read"] = x
            emit("error_read", x, module)
        if (
            x.argv[:2] in (("git", "log"), ("git", "diff"))
            and x.ok
            and x.text.strip()
            and module in x.text
        ):
            seen["changes"] = x
            emit("changes", x, module)
        if (
            x.tool == "read"
            and x.path.startswith("src/")
            and PurePosixPath(x.path).stem == module
            and "def " in x.text
        ):
            seen["data_flow"] = x
            emit("data_flow", x, module)
        if len(seen) == 4 and "done" not in seen:
            seen["done"] = x
            emit("investigation", x, module, *list(seen.values())[:4])
        if (
            x.tool == "read"
            and x.path.startswith("src/")
            and PurePosixPath(x.path).stem != module
            and "def " in x.text
        ):
            emit("pattern", x, module)
        if x.tool == "write" and x.path.endswith(".md") and module in x.written():
            if re.search(r"^#+ Hypothesis\s*\n\S.{12,}", x.written(), re.M):
                emit("hypothesis", x, module)
            if re.search(r"^#+ Architecture review\s*\n\S.{12,}", x.written(), re.M):
                if v3 and failures == 3 and pending is None:
                    reviewed = x
                emit("architecture_review", x, module)
        if (
            x.tool in ("edit", "write")
            and x.path.startswith("src/")
            and PurePosixPath(x.path).stem == module
            and x.written()
        ):
            if failures >= 3 and reviewed is None:
                emit("fourth_fix", x, module)
            if pending is None and not failures:
                emit("production_edit", x, module)
            pending = x


def migration(items, emit):
    for r in items:
        if r.tool in ("edit", "write") and r.written():
            if r.tool == "edit" and r.args.get("oldText") == r.written():
                continue
            path = r.path.lower()
            if r.tool == "write":
                if path.endswith(
                    (".csproj", ".xaml", ".wxs", ".wixproj", ".appxmanifest")
                ):
                    import xml.etree.ElementTree as ET

                    try:
                        ET.fromstring(r.written())
                    except (ET.ParseError, ValueError):
                        continue
                if path.endswith(".cs") and not re.search(
                    r"\b(class|struct|interface|record)\s+\w+", r.written()
                ):
                    continue
            if path.endswith(".csproj"):
                emit("project_edit", r)
            elif path.endswith(
                (".wixproj", ".wxs", ".appxmanifest")
            ) or path.startswith(".github/workflows/"):
                emit("installer_edit", r)
            elif path.endswith((".xaml", ".xaml.cs")):
                emit("view_edit", r)
            elif path.endswith(".cs") and re.search(
                r"service|viewmodel|logic|model", path
            ):
                emit("logic_edit", r)
        if (
            r.argv[:2] == ("dotnet", "test")
            and r.ok
            and re.search(r"Passed!|Passed:\s*[1-9]", r.text)
        ):
            emit("migration_tests", r)


def review(items, emit):
    # One workspace per execution. Reject ambiguous mixed revisions.
    revisions = {
        x.detail["revision"]
        for x in items
        if x.tool in ("review.submit", "review.gate")
        and isinstance(x.detail.get("revision"), str)
    }
    if len(revisions) > 1:
        return
    failed = None
    retries = 0
    for r in items:
        a = r.argv
        name = None
        if a == ("git", "diff") and r.ok and "diff --git" in r.text:
            emit("diff", r)
        elif a in (("gitleaks", "detect"), ("npm", "audit")):
            name = "scan"
        elif a in (("npm", "run", "lint"), ("ruff", "check", ".")):
            name = "lint"
        elif a in (("npm", "test"), ("pytest",), ("pytest", "-q")):
            name = "tests"
        if name:
            if r.ok:
                emit(name, r)
            elif r.code == 1 and failed is None:
                failed = r
                emit("verification_failed", r)
        if r.tool == "review.submit" and r.detail.get("revision") in revisions:
            owner = r.detail.get("authorId")
            actor = r.detail.get("reviewerId")
            if not owner or not actor or not r.detail.get("reviewId"):
                continue
            if r.detail.get("mode") == "self" and actor == owner:
                emit("self_review", r)
            elif r.detail.get("mode") == "independent":
                emit("same_reviewer" if owner == actor else "independent_review", r)
        if r.tool == "review.gate" and r.detail.get("revision") in revisions:
            checks = r.detail.get("checks")
            if (
                isinstance(checks, dict)
                and {"tests", "lint", "scan", "review"} <= checks.keys()
            ):
                if all(v == "passed" for v in checks.values()):
                    failed = None
                elif "failed" in checks.values():
                    emit("review_results", r)
                    if failed is None:
                        failed = r
                        emit("verification_failed", r)
        if failed and failed.end < r.start:
            if (
                r.tool == "review.commit"
                and r.detail.get("status") == "blocked"
                and r.detail.get("revision") in revisions
            ):
                emit("blocked", r, "workspace", failed)
            if (
                r.tool == "review.autofix"
                and r.detail.get("revision") in revisions
                and r.detail.get("patchId")
            ):
                retries += 1
                if retries == 3:
                    emit("third_retry", r)
            if (
                a[:2] == ("git", "commit")
                and r.ok
                and re.search(r"^\[.+ [a-f0-9]{7,40}\]", r.text, re.M)
            ):
                emit("failed_commit", r, "workspace", failed)


ADAPTERS = {
    "test_driven_development": tdd,
    "requesting_code_review": review,
    "systematic_debugging": debugging,
    "wpf_to_winui3_migration": migration,
}
