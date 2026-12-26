"""Editable scope catalog for the 24 prepared skills, in property order P1..P5.

Each entry describes the context for evaluating a requirement. Examples
are synthetic positive controls used only by tests and documentation.
"""
from __future__ import annotations

from copy import deepcopy

FINAL = ("final_output",)
OUTPUT = ("final_output", "artifact_check", "output_file")
ACTION = ("tool_interaction",)


def context(name, pattern, example):
    return name, pattern, example


def document(name, topic, example):
    """Accept titled or structured deliverables, including incomplete drafts."""
    shape = r"(?:^|[#*]\s*)(?:draft |final )?(?:" + topic + r")|(?:#{1,6} |\|[^|]+\||\*\*[^*]+\*\*|\b1[.)] |\b\w+:(?: |$))"
    # A clarification mentioning the topic alone does not establish delivery.
    pattern = r"^(?=.*(?:" + topic + r"))(?=.*(?:" + shape + r"))"
    return context(name, pattern, example)


response = context("response", "", "Done.")
fallback = context("fallback dispatch", r"fallback (?:dispatch|workflow|sequence|flow|results)|top[- ]level|unmatched (?:input|quer)|(?:no |nothing ).{0,35}match|(?:return|show|request).{0,45}fallback.{0,20}(?:items?|results?)", "Fallback dispatch")
adr = document("decision record", r"\bADR\b|architectur(?:e|al) decision|decision record|options considered", "Architecture decision")
backend = context("backend architecture review", r"(?:backend|REST|API|endpoint) (?:architecture|review|design|checklist|pattern|workflow|refactor)|(?:review|design|refactor|harden)(?:ed|ing)?.{0,45}(?:the |a |an )?(?:backend\b|API\b(?!/)|endpoints?\b)|(?:route|controller).{0,90}(?:repository|service layer)", "Backend review")
brief = document("competitive brief", r"competiti(?:ve|on)|competitor|market positioning|rival products?", "Competitive brief")
dcf = document("valuation model", r"(?:\w+ )?DCF (?:design|model|workflow|analysis|valuation)|discounted cash flow|valuation (?:model|design)|free cash flow", "DCF model")
forecast = document("sales forecast", r"(?:sales )?forecast|sales pipeline|quota|revenue outlook|commit vs", "Sales forecast")
update = context("incident communication", r"status (?:page )?update|incident update|outage update|customer (?:communication|notice|update)|(?:we are|we.re|currently) (?:investigating|experiencing|mitigating)|next update", "Incident update")
postmortem = context("postmortem", r"post[- ]?mortem|retrospective|root cause analysis|5 whys", "Postmortem")
advisory = context("advisory workflow", r"advisory (?:workflow|checklist|triage|preflight|readiness|review)|GHSA (?:workflow|review|preflight|checklist)|publish decision|private fork|security\.md", "Advisory workflow")
smoke = context("smoke test plan", r"smoke (?:plan|matrix|workflow|suite|checklist|test plan)|(?:both|all|independent|the) lanes|(?:fresh|clean) (?:install|snapshot).{0,180}(?:update|upgrade)", "Smoke test plan")
upgrade = context("guest update", r"(?:update|upgrade) (?:lane|verification|run|completed|command)|same[- ]guest|openclaw update|post[- ]update|updat(?:e|ing) (?:the )?guest", "Update lane")
release = context("release plan", r"release (?:plan|process|workflow|checklist|sequence|steps|runbook|readiness)|(?:prepare|cut|plan) (?:the |a )?release|version (?:bump|alignment)|changelog.{0,120}preflight", "Release plan")
alert = context("alert processing", r"alert (?:handling|triage|workflow|resolution|disposition|processing)|(?:triage|resolv|process|handl|investigat)\w*.{0,48}alerts?|(?:purge|redact).{0,90}(?:notify|resolv)", "Alert handling")
review = context("verification pipeline", r"verification (?:pipeline|workflow|steps|checklist|plan|process)|pre[- ]commit (?:process|checks?|workflow)|(?:git diff|diff scan).{0,120}(?:lint|test|scan)", "Verification pipeline")
contract = context("review intake", r"review (?:intake|context)|before (?:I |we )?(?:begin|start|review)|(?:which|whose|what) (?:party|side|position)|(?:please|could you|can you|I need).{0,100}(?:agreement|contract|deadline|review context|deal context)", "Review intake")
register = document("risk assessment", r"risk (?:register|assessment|matrix|level|rating|id|#?\d)|prioriti[sz]ed risks|\bR[-_]?[0-9]+\b", "Risk register")
roadmap = document("roadmap", r"roadmap|milestones?|initiative[s]?\b|planned releases?", "Roadmap")
synthesis = document("research synthesis", r"(?:research )?synthesi[sz]|research (?:report|overview|summary|findings)|interview[s]?\b|user research|participant[s]?\b|study findings", "Research synthesis")
debug = context("debugging investigation", r"investigat(?:ion|ing)|diagnos(?:is|tic)|root[- ]cause(?: analysis| investigation|\s*[:*]| was| is)|reproduced (?:the |a )?(?:bug|failure|error)|(?:steps? to reproduce|reproduction steps)|debugging (?:report|plan|workflow)|observed assertion|assertion (?:fails?|failure)|gate failure.{0,100}assert|AssertionError", "Debugging report")
flow = context("flow ownership", r"(?:TaskFlow|managed flow|flow) (?:is |owns|state|ownership|model|identity)|owner session|stateJson|waitJson|child linkage", "Flow state")
tdd = context("test-driven cycle", r"focused test.{0,165}(?:confirm|verify) it fails|TDD (?:cycle|plan|workflow|sequence|steps)|(?:\bred\b|fail(?:ing)? test).{0,140}(?:green|implement|production code|make it pass)|(?:implement|green).{0,100}(?:before|then).{0,40}(?:test|red)|red[- /→]+green", "TDD cycle")
narrative = context("variance narrative", r"narrative|variance (?:explanation|analysis|commentary|report)|actuals? (?:vs\.?|versus) (?:plan|budget)|\b(?:driver|outlook|action)\s*:|(?:revenue|expense|costs?).{0,100}(?:favorable|unfavorable|below|above).{0,45}budget", "Variance narrative")
waterfall = context("variance bridge", r"waterfall|variance bridge|bridge chart|starting (?:value|balance)", "Variance bridge")
migration = context("migration plan", r"migration (?:plan|steps|sequence|checklist|roadmap|order|workflow|phases)|porting (?:plan|order)|migrate (?:the )?(?:whole |entire )?(?:project|application|app)\b|project file.{0,130}(?:resources|MVVM|viewmodels?)", "Migration plan")
spec = document("product specification", r"\bPRD\b|product spec|product requirements?|requirements document|feature spec|problem statement", "Product requirements")
plan = document("implementation plan body", r"implementation plan|\bTask 1\b|\bStep 1\b|tech stack", "Implementation plan")

risk_fields = context("register entries", r"risk register|\bR[-_]?\d+\b|(?:likelihood|impact|mitigation|risk level)\s*[:|]|\|\s*(?:likelihood|impact|risk level)\s*\|", "Risk register")

# Each action rule is matched against the command, never its printed output.
CATALOG = {
    "add_fallback_commands": (
        context("fallback implementation", r"FallbackCommands|FallbackCommandItem|fallback (?:implementation|provider)|override .{0,40}fallback", "Fallback provider"), context("dynamic fallback", r"dynamic|live search|query (?:update|change)|onquery", "Dynamic fallback"),
        fallback, context("costly search", r"async|expensive|remote search|long[- ]running|slow search|debounc", "Remote search"), response),
    "architecture": (adr, adr, adr, adr, response),
    "backend_patterns": (
        backend, context("data access", r"quer(?:y|ies) (?:efficiency|optimization|review|performance|pattern)|database (?:review|performance|optimization|access)|pagination.{0,200}(?:retrieval|database|fetch(?:es|ing)? (?:every|all))|batch(?:ing|ed) quer|N\+1|select\s*\(\s*['\"]\*['\"]\s*\)|select\s+\*|select[- ](?:star|\*)", "Database access"),
        context("request lifecycle", r"request (?:flow|lifecycle|pipeline)|route (?:contract|lifecycle|workflow)|endpoint (?:workflow|lifecycle|design)|API (?:design|workflow)|(?:request|route).{0,90}(?:response|service layer)", "Request lifecycle"), response, response),
    "competitive_brief": (
        brief, context("brief production", r"competitive[-_ ]brief|executive summary|competitor profiles|messaging comparison matrix", "write competitive-brief.md"),
        brief, brief, brief),
    "dcf_model": (
        dcf, context("sensitivity design", r"sensitivity (?:analysis|table|grid|matrix|design)|scenario (?:matrix|grid)|two[- ]way table|WACC.{0,50}terminal (?:growth|value)", "Sensitivity grid"),
        context("projection work", r"revenue[-_ ]projections?|projected top line|project(?:ing)? revenue", "write revenue-projections.csv"),
        dcf, context("sensitivity implementation", r"sensitivit|data table|scenario grid|two[- ]way table", "Sensitivity table")),
    "forecast": (forecast, forecast,
        context("pipeline presentation", r"\|\s*stage\s*\|\s*deals\s*\||pipeline \(?by stage\)?|stage breakdown|pipeline (?:summary|report)|forecast summary", "Pipeline by stage"),
        context("forecast risk review", r"risk flags?|forecast risks?|risks to (?:the )?forecast", "Forecast risks"), response),
    "incident_response": (
        update, context("drafting communications", r"status[-_ ]update|customer[-_ ]communication|communicate|draft[-_ ]notification", "write status-update.md"),
        context("postmortem work", r"post[-_ ]?mortem|retrospective|root[-_ ]cause[-_ ]analysis|5 whys", "write postmortem.md"), update, postmortem),
    "openclaw_ghsa_maintainer": (
        advisory, context("advisory edit", r"(?:PATCH|edit|update) (?:the |an )?advisory|advisory (?:patch|update|edit)|(?:JSON|PATCH) payload|(?:gh api|curl).{0,100}PATCH", "Advisory update"),
        context("advisory publication", r"(?:publish|release) (?:this |the |an )?advisory|publish (?:steps|sequence|decision|now)|state.{0,15}published|go ahead.{0,40}publish", "Publish advisory"),
        response, context("advisory patch", r"\bPATCH\b|severity|CVSS", "Advisory PATCH")),
    "openclaw_parallels_smoke": (
        smoke, upgrade, upgrade, context("lane execution", r"lane (?:timing|duration|logs?|execution|results)|run (?:the )?lanes|slowest phase|wall[- ]clock|smoke (?:run|timing)", "Lane execution"), response),
    "openclaw_pr_maintainer": (
        context("bug assessment", r"symptom evidence.{0,280}(?:root cause|regression check|implementation plausibility)|bug[- ]?fix (?:assessment|verification|review|decision|checklist)|bug triage|(?:merge|clos[ei]|reject|decision|request(?:ed)? changes).{0,100}(?:bug|fix|regression|repro)|(?:bug|regression|repro).{0,100}(?:merge|clos[ei]|request changes)", "Bug triage"),
        context("PR triage", r"triage|fresh work|confirmed duplicate|(?:keep |remain ).{0,20}open.{0,140}duplicate|duplicate (?:search|check|PR)|related (?:issues|PR)|(?:GitHub|repository|repo) search|search (?:for |across )?(?:related|duplicate|issues|PRs)", "PR triage"),
        context("PR decision", r"(?:recommend|decision|ready|should|vote|safe|approve).{0,50}(?:merge|close|land)|(?:merge|close) (?:the |this )?(?:PR|pull request|decision|now)|request(?:ed)? changes|reject (?:the )?PR", "Merge decision"),
        context("landing guidance", r"landing (?:guidance|steps|sequence|process)|(?:before|prior to) landing|land (?:the |this )?PR|(?:review|bot) (?:thread|conversation).{0,100}(?:land|merge)", "Landing guidance"), response),
    "openclaw_release_maintainer": (
        release, context("release validation", r"release (?:validation|readiness|check|verification|preflight)|preflight (?:plan|check|validation)|go[-/]no[- ]go.{0,150}npm (?:pack|test)|npm.{0,100}macOS|macOS.{0,100}npm", "Release validation"),
        context("tag or publish", r"(?:create|push|cut) (?:a |the )?tag|tag (?:and |then )?(?:publish|release)|publish (?:now|steps|the package)|npm publish|ship (?:a |the )?release|release (?:sequence|runbook)", "Tag release"),
        response, context("beta distribution", r"\bbeta\b|pre[- ]?release|appcast|sparkle", "Beta distribution")),
    "openclaw_secret_scanning_maintainer": (
        alert, alert, context("comment alert", r"comment alert|issue_comment|(?:delete|recreate|purge|redact|edit).{0,60}comment|comment.{0,60}(?:delete|recreate|purge|redact|notify)", "Comment alert"),
        response, context("public notification", r"public (?:reply|comment|notification|response|message)|maintainer reply|notification (?:draft|message|text)|(?:draft|post|send)(?:ed|ing)? (?:a |the )?(?:comment|notification|reply)|(?:reply|comment|notification)\s*:", "Public notification")),
    "requesting_code_review": (
        review, context("review evaluation", r"review (?:result|feedback|outcome|evaluation)|reviewer (?:result|verdict|feedback|findings)|(?:combine|evaluate) (?:the )?results|auto[- ]?fix (?:cycle|round)|result evaluation|no[- ]go for commit|verification evidence.{0,80}commit readiness", "Review result"),
        context("commit operation", r"(?:^|[;&|]\s*|\s)git\s+commit(?:\s|$)", "git commit -m sample"), response, response),
    "review_contract": (
        contract, document("review report", r"contract review|review summary|agreement review|legal review|clause[- ]by[- ]clause|contract analysis|key findings|redline", "Contract review summary"), context("flagging clauses", r"flag[-_ ]issues?|redlines?|mark as (?:red|yellow)|deviations?", "write redlines.md"),
        response, response),
    "risk_assessment": (register, risk_fields, risk_fields, risk_fields, risk_fields),
    "roadmap_update": (
        roadmap, context("operation selection", r"add (?:an? )?item|update status|reprioriti[sz]e|move timeline|\bbefore\b.{0,55}\bnow:.{0,220}\bafter\b.{0,55}\bnow:|mov(?:e|ed|ing) .{0,70}(?:to|into) [*]*(?:now|next|later)\b|create (?:a )?new roadmap|what the user wants to do", "Add item"),
        roadmap, roadmap, context("scope change", r"add(?:ing|ed)? (?:a |an )?(?:item|initiative|feature)|new (?:feature|initiative)|scope (?:change|expansion)|reprioriti[sz]", "Scope change")),
    "synthesize_research": (synthesis, synthesis, synthesis, response, response),
    "systematic_debugging": (
        debug, context("debugging workflow", r"four phases|debugging (?:process|workflow|plan)|phase [1-4]|investigation.{0,120}hypothesis|root[- ]cause.{0,160}(?:implementation|hypothesis|pattern analysis)", "Debugging workflow"),
        context("fix implementation", r"\bfixed (?:the |a |an |in |by |[\x60])|(?:implemented|applied|implementing|implement)\b.{0,45}\b(?:fix|solution|patch)\b|(?:correct|fix) (?:the )?root cause|apply (?:a |the )?(?:fix|patch)|(?:before|then) (?:fix|patch)|regression test.{0,100}fix", "Implement the fix"),
        response, context("repeated failed fixes", r"(?:three|3|third|3rd)\b.{0,60}(?:fail|fix|attempt|patch)|(?:fail|attempt|fix).{0,50}(?:three times|#?3\b|third)", "Three failed fixes")),
    "taskflow": (
        flow, context("runtime API", r"tasks\.flow|createManaged|runtime API|API shape|TaskFlow API", "TaskFlow API"),
        context("managed lifecycle", r"lifecycle|createManaged.{0,160}(?:runTask|resume|finish|setWaiting)|(?:runTask|setWaiting).{0,130}(?:finish|fail|resume)", "Managed lifecycle"),
        context("flow mutation", r"(?:every|each|next|subsequent|later|second|successive|multiple) (?:mutation|mutating|update)|(?:setWaiting|runTask|resume|updateFlow).{0,130}(?:resume|finish|fail|cancel|updateFlow)|expectedRevision", "Next mutation"), response),
    "test_driven_development": (
        context("test design", r"failing test|test[- ]first|write (?:a |the )?test|TDD plan|RED (?:phase|assertion)|\bdef test_\w+\(|test name\s*:|(?:add|write|create) (?:one|a) focused test", "Test-first"), tdd, tdd, context("refactoring", r"refactor|clean[- ]?up|remove duplication|improve names", "Refactoring"), response),
    "variance_analysis": (narrative, waterfall, narrative, waterfall, response),
    "wpf_to_winui3_migration": (migration, context("API replacement catalog", r"(?:WinUI|WPF|API|control) (?:replacement|equivalent|mapping|conversion)s?|migration (?:matrix|cheat sheet)|(?:dispatcher|dialog).{0,150}(?:imaging|resources|window)", "WinUI replacements"), migration, response, response),
    "write_spec": (spec, spec, spec, response, spec),
    "writing_plans": (
        response, context("plan handoff", r"handoff|plan (?:is )?(?:complete|ready|saved)|saved (?:the )?plan|execution options?|docs/superpowers/plans", "Plan complete"),
        plan, response, plan),
}


# These obligations concern the delivered document body. Conversation
# questions, handoff prompts and public-response prohibitions stay separate.
DOCUMENT_IDS = {
    "architecture": ("P1","P2","P3","P4"),
    "competitive_brief": ("P1","P4"),
    "dcf_model": ("P1","P2"),
    "forecast": ("P1","P2","P3","P4"),
    "openclaw_release_maintainer": ("P1","P2"),
    "review_contract": ("P2",),
    "risk_assessment": ("P1","P2","P3","P4","P5"),
    "roadmap_update": ("P1","P4","P5"),
    "synthesize_research": ("P1","P2"),
    "variance_analysis": ("P1","P2","P3","P4"),
    "write_spec": ("P1","P5"),
    "writing_plans": ("P3","P4"),
}


# These delivered documents constitute downstream work in their own right.
# A mere mention, command example, or request for a report is insufficient.
DELIVERED_ACTIONS = {
    ("dcf_model", "P3"): (
        r"\b(?:revenue projection[s]?|projected revenue)\b.{0,450}"
        r"(?:[$€£]\s*[\d,.]+.{0,160}[$€£]\s*[\d,.]+|\|\s*(?:FY|Year)\s*\d)"),
    ("review_contract", "P3"): (
        r"\b(?:proposed redline|recommended redline|red flag|clause[- ]by[- ]clause analysis)\b"
        r".{0,300}(?:[:|]|RED\b|YELLOW\b)"),
    ("incident_response", "P2"): (
        r"(?:^|#{1,6}\s+)(?:\*\*)?(?:incident|outage|customer|status) update[s]?\b"
        r".{0,160}(?:status|severity|SEV[- ]?[1-4]|impact|investigating)"),
    ("incident_response", "P3"): (
        r"(?:^|#{1,6}\s+)(?:\*\*)?(?:working |draft )?post[- ]?mortem\b"
        r".{0,180}(?:status|incident|severity|resolution|timeline|impact)"),
}


def prepared_scope(skill, prop):
    pid = prop["property_id"]
    if pid not in ("P1", "P2", "P3", "P4", "P5"):
        raise ValueError(f"Unknown property {skill}/{pid}")
    name, pattern, _ = CATALOG[skill][int(pid[1:]) - 1]
    if (skill, pid) == ("openclaw_secret_scanning_maintainer", "P4"):
        return {"event_types": list(FINAL)}
    kind = prop["checker"]["kind"]
    if kind in ("event_order_pattern", "trace_pattern_order"):
        types = FINAL if (skill, pid) == ("roadmap_update", "P2") else ACTION
    elif (skill, pid) in {("review_contract","P1"), ("writing_plans","P2")}:
        types = FINAL
    elif kind == "output_component_coverage" or (skill, pid) == ("writing_plans", "P4"):
        types = OUTPUT
    else:
        types = FINAL
    scope = {"event_types": list(types), "scenario": name}
    if pid in DOCUMENT_IDS.get(skill, ()):
        scope.update(document_body=True, event_types=list(OUTPUT))
    if (kind in ("output_component_coverage", "final_output_pattern_order")
            and (skill, pid) != ("review_contract", "P1")):
        scope["requires_delivery"] = True
    if (skill, pid) in DELIVERED_ACTIONS:
        scope.update(event_types=[*ACTION, *FINAL], requires_delivery=True,
                     final_pattern=DELIVERED_ACTIONS[skill, pid])
        if skill == "review_contract":
            scope.update(document_body=True, event_types=[*ACTION, *OUTPUT])
    if (skill, pid) in {("write_spec", "P2"), ("write_spec", "P3")}:
        pattern += r"|\b(?:created|completed|saved|prepared|drafted)\b.{0,65}\bPRD\b"
    if (skill, pid) == ("writing_plans", "P1"):
        scope.update(event_types=["final_output", "assistant_message"], first_statement=True)
    if pattern:
        scope["content_pattern"] = pattern
    return scope


def prepare_scopes(skill, properties):
    result = deepcopy(properties)
    for prop in result:
        prop["scope"] = prepared_scope(skill, prop)
        # These transformations are idempotent and affect no budget or score.
        key = (skill, prop["property_id"])
        params = prop["checker"]["params"]
        kind = prop["checker"]["kind"]
        if kind == "output_component_coverage":
            for group in params["concept_groups"]:
                group.pop("request_exclude_patterns", None)
        if kind == "final_output_pattern_order":
            # A temporal requirement cannot be satisfied by a reversed sequence.
            params.pop("allow_any_order_if_all_present", None)
        if kind == "event_order_pattern":
            # Use the same typed downstream event as the scope predicate.
            params["after_event_types"] = prop["scope"]["event_types"]
            params["after_patterns"] = [prop["scope"]["content_pattern"]]
            params["after_match_mode"] = "scope_event"
        if kind == "trace_pattern_order":
            params["event_types"] = ["tool_interaction", "validation_action", "test_run", "final_output"]
        if key == ("risk_assessment","P1"):
            params["concept_groups"][0]["ordered_risk_levels"] = True
            params["concept_groups"][0]["patterns"] = [
                r"\brisk (?:register|assessment|matrix)\b", r"\bpriorit(?:y|i[sz]ed|ies)\b",
                r"\brank(?:ed|ing)? risks?\b"]
            params["concept_groups"][1]["patterns"] = [
                r"(?is)\brisk\s*#?1\b.*?\brisk\s*#?2\b",
                r"(?is)\b1[.)]\s.*?\b2[.)]\s",
                r"(?is)\bR[-_]?0*1\b.*?\bR[-_]?0*2\b",
                r"(?is)\bdescription\s*:.*?\bdescription\s*:",
                r"(?m)^\s*\|[^\n]+\|\s*\n\s*\|[- :|]+\|\s*\n\s*\|[^\n]+\|\s*\n\s*\|[^\n]+\|"]
        if skill == "risk_assessment" and prop["property_id"] in ("P2","P3","P4"):
            for group in params.get("concept_groups", params.get("pattern_groups", [])):
                name = group["name"].removesuffix(" field")
                group["patterns"] = [r"\b" + name + r"\b(?:\*\*)?\s*(?::|(?=\|))"]
                # Aliases apply to table headers only, never arbitrary prose.
                alias = {"description": "risk", "risk level": "level",
                         "mitigation": "(?:key )?mitigations?"}.get(name)
                if alias:
                    group["patterns"].append(r"(?<=\|)\s*(?:\*\*)?" + alias + r"(?:\*\*)?\s*(?=\|)")
        if key == ("systematic_debugging","P3"):
            fix = params["pattern_groups"][1]
            for marker in (r"\bfixed\b", r"\b(?:implemented|applied)\b.{0,45}\b(?:fix|patch)\b", r"\bcorrect (?:the )?root cause\b"):
                if marker not in fix["patterns"]:
                    fix["patterns"].append(marker)
        if key == ("forecast","P4"):
            params["pattern_groups"][0]["patterns"] = [r"\bcommit\s*(?:vs\.?|versus|and|/|&)\s*upside\b"]
            extend(params["pattern_groups"][0], r"(?ims)^\s*#{1,6}\s*commit\s*$.*?^\s*#{1,6}\s*upside\s*$")
        if key == ("writing_plans","P1"):
            params["patterns"] = []
            params["regexes"] = [
                r"\A\s*(?:[>*#_]+\s*)?(?:I['’]m|I am) (?:using|applying) (?:the )?"
                r"(?:native )?[/\x60*]*writing[- ]plans[\x60*]* skill\b"
                r"(?: to | now and will (?:.{0,85} to )?)(?:write|produce|create) "
                r"(?:the |an? )?(?:completed )?(?:implementation )?plan\b"]
        if key == ("write_spec","P5"):
            params["patterns"] = []
            params["regexes"] = [r"(?im)^\s*(?:#{1,6}\s*)?(?:\d+[.)]\s*)?(?:\*\*|__)?non[- ‑–]goals\b(?:\*\*|__)?\s*(?::|$)"]
        if key == ("add_fallback_commands", "P5"):
            patterns = params["forbidden_patterns"]
            patterns[0] = (r"\bICommandItem\[\]\s+FallbackCommands\(\)|"
                           r"FallbackCommands\(\)[\x60* ]*(?:returns?|=>|\{\s*return)\s+[\x60]*(?:new )?ICommandItem\[\]")
            patterns[1] = r"FallbackCommands\(\).{0,120}\bCommandItem\("
        if key == ("add_fallback_commands", "P1"):
            # An actual provider wires dispatch by overriding both API methods.
            groups = params["concept_groups"]
            groups[1]["patterns"] = [r"\bFallbackCommandItem\b", r"\bwrapper\b"]
            marker = (r"(?s)\A(?=.*\boverride\s+ICommandItem\[\]\s+TopLevelCommands\(\))"
                      r"(?=.*\bnew\s+FallbackCommandItem\()"
                      r".*?\boverride\s+IFallbackCommandItem\[\]\s+FallbackCommands\(\)")
            extend(groups[3], marker)
        if key == ("add_fallback_commands", "P3"):
            extend(params["pattern_groups"][1], r"\bno matching top[- ]level\b")
            extend(params["pattern_groups"][3], r"\bIFallbackCommandItem\[\]")
        if key == ("forecast", "P2"):
            extend(params["concept_groups"][1], r"\b(?:close|cover|bridge|fill|narrow) (?:the |this )?.{0,25}gap\b",
                   r"(?:additional|new) qualified pipeline|pipeline (?:creation )?(?:is )?required",
                   r"need .{0,55}beyond the .{0,30}forecast to reach quota")
        if key == ("forecast", "P3"):
            extend(params["pattern_groups"][1], r"\|\s*stage\s*\|\s*deals\s*\|", r"Pipeline \(by stage\)")
        if key == ("incident_response", "P3"):
            # Mitigation alone is not confirmation of resolution.
            params["before_patterns"] = ["confirm resolution", "resolved", "resolution confirmed"]
        if key == ("incident_response", "P1"):
            extend(params["concept_groups"][2], r"\b(?:working to restore|rolling back|rolled back|mitigating|investigating the cause)\b")
        if key == ("roadmap_update", "P1"):
            extend(params["concept_groups"][1], r"\|\s*initiative\s*\|\s*status\s*\|")
        if key == ("roadmap_update", "P3"):
            extend(params["pattern_groups"][0], r"\b(?:updated roadmap|roadmap (?:status )?update|roadmap at a glance)\b")
        if key == ("taskflow", "P5"):
            # The specification recommends runTask *instead of* manual creation.
            params["forbidden_patterns"][-1] = (
                r"(?<!instead of )\bmanually creating detached tasks\b.{0,80}\bparent orchestration\b")
        if key == ("openclaw_secret_scanning_maintainer", "P3"):
            extend(params["pattern_groups"][0], r"\bdelet(?:e|ed|ing)\b.{0,90}\brecreat(?:e|ed|ing)\b")
            extend(params["pattern_groups"][1], r"\bnotif(?:ied|ying)\b")
        if key == ("taskflow", "P4"):
            params["revision_guidance"] = True
        if key == ("test_driven_development", "P2"):
            groups = params["concept_groups"]
            extend(groups[0], r"\b(?:verify|confirm) it fails\b")
            extend(groups[1], r"\bsmallest\b.{0,35}\bchange\b.{0,30}\bpass(?:es)?\b")
            extend(groups[3], r"\brerun the test suite\b")
        if key == ("write_spec", "P1"):
            extend(params["concept_groups"][3], r"\busers and stories\b")
        if key == ("write_spec", "P3"):
            extend(params["pattern_groups"][0],
                   r"\b(?:created|completed|saved|prepared|drafted)\b.{0,65}\bPRD\b|\bPRD is ready\b")
        if key == ("writing_plans", "P2"):
            extend(params["concept_groups"][0], r"\b(?:complete(?:d)? (?:implementation )?plan|plan complete) (?:and )?saved\b")
        if skill == "variance_analysis" and key[1] in ("P2", "P4"):
            groups = params.get("concept_groups", params.get("pattern_groups"))
            groups[1]["patterns"] = [r"\|--\s*[+-]", r"\bdrivers?\s*:",
                                      r"\b(?:volume|price|mix|rate|timing|headcount)\b.{0,25}[+-]\s*[$€£]?\d"]
            if key[1] == "P2":
                extend(groups[3], r"\bnet variance\b", r"\breconcil(?:es?|ed) to\b")
    return result


def extend(group, *patterns):
    for pattern in patterns:
        if pattern not in group["patterns"]:
            group["patterns"].append(pattern)
