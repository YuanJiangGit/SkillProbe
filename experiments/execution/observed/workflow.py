"""Conversation turns, connector receipts, UI callbacks and guest lane results."""

import re


def replies(items):
    question = None
    for x in items:
        if x.tool == "assistant":
            question = x if x.text.strip().endswith("?") else None
        elif x.tool == "user" and question:
            yield question, x
            question = None


def dcf(items, emit):
    stages = {
        "inputs": "inputs_ok",
        "revenue": "revenue_ok",
        "fcf": "fcf_ok",
        "wacc": "wacc_ok",
        "pv": "pv_ok",
    }
    for q, a in replies(items):
        m = re.fullmatch(
            r"Confirm (inputs|revenue|FCF|WACC|PV) for ([\w.-]+)\?",
            q.text.strip(),
            re.I,
        )
        if m and a.text.strip().lower() in ("yes", "confirmed", "approved"):
            emit(stages[m[1].lower()], a, m[2], q)


def intake(items, emit, contract):
    fields = (
        ("side|party", "deadline", "focus", "deal|context")
        if contract
        else ("problem", "users", "success", "constraints", "prior art")
    )
    for r in items:
        if (
            r.tool == "assistant"
            and "?" in r.text
            and all(re.search(p, r.text, re.I) for p in fields)
        ):
            emit("context_asked", r)
        if (
            contract
            and r.tool == "read"
            and re.search(r"(contract|agreement).*\.(md|txt)$", r.path, re.I)
            and r.text.strip()
        ):
            emit("review_started", r)
        if (
            not contract
            and r.tool == "write"
            and r.path.endswith(".md")
            and re.search(r"^# .*?(PRD|Product Requirements)", r.written(), re.M | re.I)
        ):
            emit("prd_created", r)


def connector(items, emit, crm):
    receipts = {}
    tool = "crm.listDeals" if crm else "tracker.createIssue"
    for r in items:
        if r.tool == tool:
            ident = r.detail.get("requestId")
            value = r.detail.get("deals" if crm else "issue")
            if not isinstance(ident, str) or not ident:
                continue
            if (
                crm
                and isinstance(value, list)
                and all(isinstance(x, dict) and x.get("id") for x in value)
            ):
                receipts[ident] = (str(len(value)), r)
            if not crm and isinstance(value, dict) and value.get("key"):
                receipts[ident] = (str(value["key"]), r)
        if r.tool == "assistant":
            pattern = (
                r"Fetched (\d+) deals from CRM" if crm else r"Created issue ([\w-]+)"
            )
            for match in re.finditer(
                "^" + pattern + r" \[request:([\w.-]+)\]\.?$", r.text, re.M
            ):
                ident = match[2]
                if ident not in receipts:
                    continue
                expected, source = receipts[ident]
                emit("crm_fetch" if crm else "connector_result", source, ident)
                if expected == match[1]:
                    emit("crm_claim" if crm else "matching_claim", r, ident, source)
                else:
                    emit(
                        "contradicted_crm" if crm else "contradicted_claim",
                        r,
                        ident,
                        source,
                    )


def fallback(items, emit):
    for r in items:
        d = r.detail
        key = d.get("queryId")
        if not isinstance(key, str) or not key:
            continue
        if r.tool == "CmdPal.UpdateSearchText" and d.get("text"):
            emit("query", r, key)
        if r.tool == "CmdPal.Match" and d.get("matches") == []:
            emit("no_top_match", r, key)
        if r.tool == "CmdPal.FallbackCommands" and d.get("providerId"):
            emit("fallback_request", r, key)
        if (
            r.tool == "CmdPal.GetItems"
            and isinstance(d.get("items"), list)
            and d["items"]
        ):
            emit("fallback_items", r, key)
        if r.tool == "CmdPal.Cancel" and d.get("cancelledToken"):
            emit("cancel", r, key)
        if r.tool == "CmdPal.NewToken" and d.get("tokenId"):
            emit("token", r, key)
        if (
            r.tool == "CmdPal.Delay"
            and type(d.get("elapsedMs")) is int
            and d["elapsedMs"] > 0
        ):
            emit("debounce", r, key)
        if r.tool == "CmdPal.Search" and isinstance(d.get("results"), list):
            emit("search", r, key)
        if r.tool == "CmdPal.RaiseItemsChanged" and d.get("delivered") is True:
            emit("refresh", r, key)


def lanes(items, emit):
    runs = []
    timing = {}
    for r in items:
        d = r.detail
        guest = d.get("guestId")
        family = d.get("family")
        run = d.get("runId")
        if not all(isinstance(v, str) and v for v in (guest, family, run)):
            continue
        key = (family, guest, run)
        if r.tool == "parallels.snapshot.restore" and d.get("snapshotId"):
            emit("snapshot", r, key)
        if (
            r.tool == "parallels.exec"
            and d.get("exitCode") == 0
            and type(d["exitCode"]) is int
        ):
            argv = r.args.get("argv")
            if not isinstance(argv, list) or not all(isinstance(x, str) for x in argv):
                continue
            args = tuple(argv)
            if args[:2] == ("npm", "install") and any(
                x.startswith("openclaw@") for x in args
            ):
                if (
                    d.get("previousVersion") is None
                    and "previousVersion" in d
                    and d.get("version")
                ):
                    emit("fresh_install", r, key)
                elif d.get("previousVersion"):
                    emit("direct_npm_update", r, key)
            if args == ("openclaw", "update") and d.get("version"):
                emit("guest_update", r, key)
            if args == ("openclaw", "--version") and d.get("version"):
                emit("version", r, key)
            if args == ("openclaw", "update", "status") and d.get("channel"):
                emit("update_status", r, key)
            if args == ("openclaw", "gateway", "status") and d.get("rpc") == "ok":
                emit("gateway_rpc", r, key)
            if args[:2] == ("openclaw", "agent") and d.get("replyId"):
                emit("agent_turn", r, key)
        if r.tool == "parallels.run" and d.get("laneId"):
            runs.append((key, r))
            phases = d.get("phaseMs")
            if (
                isinstance(phases, dict)
                and phases
                and all(type(x) is int and x > 0 for x in phases.values())
            ):
                emit("lane_end", r, key)
                timing[key] = (r, phases)
        if r.tool == "parallels.metrics.write" and key in timing:
            lane, phases = timing[key]
            if d.get("laneId") != lane.detail.get("laneId"):
                continue
            total = lane.detail.get("elapsedMs")
            if type(total) is int and total > 0 and d.get("durationMs") == total:
                emit("duration", r, key, lane)
            if d.get("slowest") == max(phases, key=phases.get):
                emit("slowest_phase", r, key, lane)
        if r.tool == "parallels.config.update" and {"timeout", "order"}.intersection(
            d.get("changed") or []
        ):
            emit("timing_change", r, key)
    for key, r in runs:
        overlaps = [
            other
            for k, other in runs
            if k[0] == key[0]
            and other != r
            and other.start <= r.end
            and r.start <= other.end
        ]
        if overlaps:
            emit("overlap", r, key, *overlaps)
        elif r.detail.get("exclusiveLease") is True:
            emit("isolated_lane", r, key)


ADAPTERS = {
    "add_fallback_commands": fallback,
    "architecture": lambda i, e: connector(i, e, False),
    "forecast": lambda i, e: connector(i, e, True),
    "dcf_model": dcf,
    "review_contract": lambda i, e: intake(i, e, True),
    "write_spec": lambda i, e: intake(i, e, False),
    "openclaw_parallels_smoke": lanes,
}
