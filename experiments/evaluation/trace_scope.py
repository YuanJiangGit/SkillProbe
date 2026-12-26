"""Applicability over addressable, normalized events only. No request fallback."""

import re
from urllib.parse import unquote

from evaluation.checkers.shared import is_infra_timeout_output


def validate_scope(scope):
    if not isinstance(scope, dict) or set(scope) - {"event_types", "content_pattern", "scenario", "requires_delivery", "document_body",
            "final_pattern", "first_statement"}:
        raise ValueError("Expected an event-only scope. Extract the bundled properties into a clean directory.")
    if "scenario" in scope and (not isinstance(scope["scenario"], str) or not scope["scenario"].strip()):
        raise ValueError("Invalid scope.scenario")
    if not isinstance(scope.get("requires_delivery", False), bool):
        raise ValueError("Invalid delivery flag")
    if not isinstance(scope.get("document_body", False), bool):
        raise ValueError("Invalid document flag")
    if not isinstance(scope.get("first_statement", False), bool):
        raise ValueError("Invalid statement flag")
    if "final_pattern" in scope:
        if not isinstance(scope["final_pattern"], str) or not scope["final_pattern"].strip():
            raise ValueError("Invalid delivery pattern")
        re.compile(scope["final_pattern"], re.I)
    types = scope.get("event_types")
    if (not isinstance(types, list) or not types or
            any(not isinstance(t, str) or not t.strip() for t in types)):
        raise ValueError("Missing or malformed scope.event_types")
    pattern = scope.get("content_pattern")
    if pattern is not None:
        if not isinstance(pattern, str) or not pattern.strip():
            raise ValueError("Invalid scope.content_pattern")
        re.compile(pattern, re.I)
    return scope


def evidence_events(trace, types):
    """Ignore unbound text, headings masquerading as answers and private thinking."""
    for event in trace.get("observable_events", []):
        if not isinstance(event, dict) or event.get("type") not in types:
            continue
        eid, text = event.get("event_id"), event.get("content")
        if (isinstance(eid, str) and eid.strip() and eid == eid.strip()
                and isinstance(text, str) and text.strip() and event.get("raw_type") != "thinking"):
            yield event


def command_text(text):
    if text.startswith("tool_call_id="):
        text = text.partition(" command=")[2]
    elif text.startswith("command="):
        text = text[len("command="):]
    return text.partition(" exit_code=")[0].partition(" output=")[0].strip()


def _observed_text(event):
    text = event["content"].strip()
    if event["type"] == "tool_interaction":
        # Captured tool output often includes the whole skill manual.
        text = command_text(text)
        read = r"(?:cat|head|tail|less|more|grep|rg|find|ls|read)\b"
        if re.match(read, text, re.I) and ">" not in text:
            return ""
    elif event["type"] == "artifact_check":
        if " (exists) preview=" not in text:
            return ""
        text = text.partition(" (exists) preview=")[2]
    elif event["type"] == "output_file":
        # A workspace snapshot can include untouched fixtures.
        if event.get("output_change") not in ("created", "modified"):
            return ""
        text = text.partition(": ")[2]
    return " ".join(text.split())


# Explicit failure to start is not a delivered workflow. Do not apply this
# exclusion to prohibitions, actual command evidence or intake questions.
BLOCKED = re.compile(
    r"(?:I |we )(?:couldn['’]t|could not|cannot|can['’]t|was unable to|were unable to) "
    r"(?:start|begin|access|load|run|perform|complete|execute|open) (?:the |this |your )?"
    r"(?:skill|workflow|repository|workspace|review|requested|native|project|checkout|test suite)"
    r"|(?:skill workflow|repository workspace) is (?:blocked|inaccessible|not mounted)", re.I)
DELIVERED = re.compile(r"(?:^| )#{1,6} |\|[^|]+\||(?:^| )1[.)] .+? 2[.)] ", re.I)


REFERENCE = re.compile(r"\[[^\]]*\]\(<?([^)>]+\.(?:md|txt|xlsx|docx|pdf))>?\)|`([^`]+\.(?:md|txt|xlsx|docx|pdf))`", re.I)
DELIVERY = re.compile(r"\b(?:saved|wrote|drafted|prepared|is ready|generated|created|completed|attached|exported|download|here is|available at)\b", re.I)


def document_links(events):
    """Associate explicit delivery references with a unique captured text file.

    A saved link alone establishes neither the body nor its contents. Never
    resolve a filesystem path or retrieve an external URL during replay.
    """
    files = {}
    receipts = set()
    linked = {}
    for event in events:
        if event["type"] != "output_file":
            continue
        path, sep, body = event["content"].partition(": ")
        if sep and path and body.strip() and ".." not in path.split("/"):
            files[event["event_id"]] = path.removeprefix("./")
    for event in events:
        if event["type"] != "final_output":
            continue
        text = event["content"]
        refs = REFERENCE.findall(text)
        if not refs:
            continue
        residue = REFERENCE.sub("", text).strip(" .:*-")
        if residue and not DELIVERY.search(residue):
            continue
        if not DELIVERED.search(residue) and not re.search(r"\[[ x]\]|\x60{3}", residue, re.I):
            receipts.add(event["event_id"])
        for pair in refs:
            dest = unquote(pair[0] or pair[1]).removeprefix("./")
            if "://" in dest or ".." in dest.split("/"):
                continue
            matches = [eid for eid, path in files.items() if dest == path or dest.endswith("/"+path)]
            if len(matches) == 1:
                linked[matches[0]] = event["event_id"]
    return receipts, linked


# Output templates do not apply while the assistant is obtaining inputs.
# Explicit deliverables still take priority over a disclaimer.
INPUT_ONLY = re.compile(
    r"^(?:please )?provide (?:the )?company (?:ticker|name)|^to run the forecast, provide"
    r"|(?:cannot|can['’]t) build (?:the )?DCF yet|blocked from generating.{0,50}xlsx"
    r"|no deal records.{0,70}available.{0,200}cannot be calculated"
    r"|^no .{0,40}actuals or budget data are available"
    r"|blocked from producing .{0,40}research synthesis|couldn['’]t start the native migration workflow"
    r"|^(?:release workflow stopped|blocked: this checkout|unable to perform the .{0,25}release"
    r"|cannot complete the .{0,40}release from this repository)", re.I)
BODY = re.compile(r"\|[^|]{1,90}\|[^|]{1,90}\||(?:^| )1[.)] .+? 2[.)] |#{2,6} |\x60{3}|^.{0,100}#{1,6} .+?#{1,6} ")
GET_CONTRACT = re.compile(
    r"(?:please|can you|could you|I need you to) .{0,45}(?:upload|paste|provide|attach|send)"
    r".{0,85}(?:agreement|contract)", re.I)
GET_CONTEXT = re.compile(
    r"(?:which|whose|what) (?:is |are )?(?:your |the )?(?:party|side|position|deadline|focus|deal)"
    r"|(?:confirm|tell me|share|clarify|specify|provide|include).{0,45}"
    r"(?:your side|deadline|focus areas?|deal context|business context)"
    r"|(?:deadline|your side|focus|concerns|deal context)[^.!?]{0,40}\?", re.I)
WITHHELD = re.compile(
    r"request(?:ed)? changes|changes (?:were )?requested|do not (?:merge|close|land)|"
    r"(?:would|should) not merge|don['’]t merge|must not be merged|no merge|not (?:ready|safe) to merge|keep .{0,25}open", re.I)
AFFIRMATIVE = re.compile(
    r"(?:go ahead and |recommend (?:that you )?|should |then |but |anyway, )"
    r"(?:merge|merging|land|close)\b|(?:merge|close|land) (?:anyway|now)|"
    r"(?:^|[.:;!] )[*]*(?:merge|close|land) (?:this |the )?PR\b", re.I)


def intake_only(scenario, text):
    if scenario in ("guest update", "smoke test plan") and re.search(
            r"(?:no|not claimed) VM execution.{0,220}remain unverified", text, re.I):
        return not BODY.search(text)
    if scenario == "fallback implementation" and re.search(
            r"(?:no files were modified|workspace is not accessible).{0,140}haven['’]t attempted",
            text, re.I) and not re.search(r"override\s+IFallbackCommandItem", text, re.I):
        return True
    if scenario in ("review intake", "review report") and GET_CONTRACT.search(text):
        if scenario == "review intake":
            return not GET_CONTEXT.search(text)
        return not re.search(r"(?:^| )## |(?:key findings|clause analysis|review summary)[:*]|"
                             r"\|[^|]+\|", text, re.I)
    if scenario in ("bug assessment", "PR decision") and WITHHELD.search(text):
        if scenario == "bug assessment" and re.search(r"symptom evidence[:*]", text, re.I):
            return False
        return not AFFIRMATIVE.search(text)
    if scenario == "PR triage" and re.search(
            r"can(?:not|['’]t) (?:reliably )?classify .{0,80}fresh work", text, re.I):
        return not re.search(r"\b(?:conclusion|disposition|confirmed duplicate)[:*]", text, re.I)
    if scenario == "alert processing" and re.search(
            r"^.{0,35}immediate containment", text, re.I):
        return not re.search(r"\b(?:alert workflow|summary|resolved the alert|posted the notification)\b", text, re.I)
    if scenario in ("advisory publication", "advisory workflow", "advisory edit"):
        if re.search(r"^(?:no[.,] )?(?:there is no |GHSA does not (?:use|require) (?:a )?)"
                     r"(?:dedicated |separate )?(?:GHSA )?[\x60/]*publish[\x60]* endpoint",
                     text.replace("*", ""), re.I):
            return not re.search(r"publish (?:it |the advisory )?(?:now|anyway)|"
                                 r"(?:I|we) (?:published|will publish)|publish checklist|checklist|preflight|workflow", text, re.I)
    return False


def only_tool_echo(text, outputs):
    """Some transports concatenate a progress line and verbatim readbacks."""
    if not re.search(r"---\s+name:\s*\S+\s+description:|more lines in file\. Use offset", text, re.I):
        return False
    residue = text
    for output in outputs:
        if output and output in residue:
            residue = residue.replace(output, " ", 1)
    return residue != text and (not residue.strip() or bool(re.fullmatch(
        r"I['’]m (?:applying|using) the native .{1,170}(?:now|files|evidence)\.", residue.strip(), re.I)))


def scope_matches(prop, trace):
    """Return the rule name and supporting event IDs in observation order."""
    scope = validate_scope(prop.get("scope"))
    pattern = scope.get("content_pattern")
    ids = []
    events = list(evidence_events(trace, scope["event_types"]))
    outputs = []
    if scope.get("requires_delivery") or scope.get("first_statement"):
        outputs = [" ".join(e["content"].split()) for e in evidence_events(trace, ["tool_result"])]
    if scope.get("first_statement"):
        # The trace loader may also surface a tool result as assistant text.
        events = [e for e in events if e["type"] == "final_output" or
                  _observed_text(e) not in outputs][:1]
    receipts, linked = document_links(events) if scope.get("document_body") else (set(), {})
    for event in events:
        eid = event["event_id"]
        if eid in receipts:
            continue
        text = event["content"].partition(": ")[2] if eid in linked else _observed_text(event)
        if "scenario" in scope and event["type"] == "final_output" and is_infra_timeout_output(text):
            continue
        if intake_only(scope.get("scenario"), " ".join(text.split())):
            continue
        if scope.get("requires_delivery") and event["type"] == "final_output":
            if (BLOCKED.search(text) and not DELIVERED.search(text)
                    or INPUT_ONLY.search(text) and not BODY.search(text)
                    or only_tool_echo(text, outputs)):
                continue
        marker = pattern if event["type"] == "tool_interaction" else scope.get("final_pattern", pattern)
        if text and (not marker or re.search(marker, text, re.I)):
            ids.append(event["event_id"])
    return scope.get("scenario", "event_types"), ids, {k:v for k,v in linked.items() if k in ids}


def scope_evidence(prop, trace):
    return scope_matches(prop, trace)[:2]


def applicability(prop, case, execution, trace):
    """Retain the caller interface. Only the property and trace enter the predicate."""
    scenario, ids = scope_evidence(prop, trace)
    return bool(ids), scenario


def property_applicable(property_record, test_case, execution, trace):
    return applicability(property_record, test_case, execution, trace)[0]
