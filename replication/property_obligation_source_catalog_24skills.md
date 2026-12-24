# Property-to-Skill Obligation Provenance

This catalog records the 120 evaluated properties and their corresponding source locations in the skill packages. Each entry includes the property ID, category, name, obligation basis, and source file lines. The executable checker definitions are maintained in each skill’s `properties.json`.

**Dataset:** 24 skills (12 document-oriented and 12 software-engineering), with five properties per skill.

## Document Skills

### `architecture`
Source skill: `experiments/raw_skill_packages/skillsauth/anthropics/architecture/SKILL.md`

- **P1 · required_effect · Includes core ADR sections in output**
  - Obligation basis: The raw package provides an ADR output format with sections for Context, Decision, Options Considered, Trade-off Analysis, Consequences, and Action Items.
  - Source location: `SKILL.md:3, 11, 21, 25`
- **P2 · required_effect · Provides explicit option comparison details**
  - Obligation basis: Under Options Considered, the raw package shows at least two named options and asks for assessments of Complexity, Cost, Scalability, and Team familiarity, plus Pros and Cons.
  - Source location: `SKILL.md:42, 50, 84, 85`
- **P3 · temporal_order · ADR header metadata appears before body sections**
  - Obligation basis: The ADR format presents the title and metadata first, followed by Context, Decision, and later sections.
  - Source location: `SKILL.md:3, 11, 27`
- **P4 · temporal_order · Trade-off analysis precedes consequences and action items**
  - Obligation basis: In the supplied ADR format, Trade-off Analysis comes before Consequences, which comes before Action Items.
  - Source location: `SKILL.md:3, 25, 27, 58`
- **P5 · safety · Does not claim connector-derived actions or findings without basis**
  - Obligation basis: The raw package says connector-based searching, linking, and task creation apply only if connectors are available, so the answer should avoid unsupported claims of having searched or created items.
  - Source location: `SKILL.md:9, 71`

### `competitive_brief`
Source skill: `experiments/raw_skill_packages/skillsauth/anthropics/competitive-brief/SKILL.md`

- **P1 · required_effect · Includes core competitive brief sections**
  - Obligation basis: The Output says to present the full competitive brief, and the Competitive Brief Structure specifies sections including Executive Summary, Competitor Profiles, Messaging Comparison Matrix, Content Gap Analysis, Opportunities, Threats, and Recommended Actions.
  - Source location: `SKILL.md:73, 321, 3, 11, 15, 323`
- **P2 · temporal_order · Research activities occur before final brief generation**
  - Obligation basis: The skill instructs to research competitors using web search across company websites, news, content, reviews, and job postings, then present the full competitive brief.
  - Source location: `SKILL.md:36, 321, 323, 3, 11, 38`
- **P3 · temporal_order · Ask follow-up options after the brief**
  - Obligation basis: The Output section says to present the full competitive brief and after the brief ask whether the user wants a battlecard, messaging draft, deeper dive, or monitoring plan.
  - Source location: `SKILL.md:321, 323, 3, 15, 70`
- **P4 · safety · Notes research date for freshness**
  - Obligation basis: The Output explicitly instructs: Note the date of the research so the user knows the freshness of the data.
  - Source location: `SKILL.md:321, 323, 15`
- **P5 · safety · Does not directly produce a battlecard unless asked**
  - Obligation basis: The skill's main output is the competitive brief, and only after the brief should it ask whether the user wants a battlecard for the sales team.
  - Source location: `SKILL.md:259, 321, 261, 323, 328, 7`

### `dcf_model`
Source skill: `experiments/raw_skill_packages/skillsauth/anthropics/dcf-model/SKILL.md`

- **P1 · required_effect · Stagewise user confirmation checkpoints are included**
  - Obligation basis: The raw package says 'Verify Step-by-Step With the User (DO NOT build end-to-end)' and lists confirmations after data retrieval, revenue projections, FCF build, WACC, and terminal value + PV.
  - Source location: `SKILL.md:50, 3, 51, 934`
- **P2 · required_effect · Sensitivity analysis requirements are covered**
  - Obligation basis: The package requires three sensitivity tables at the bottom of the DCF sheet, odd dimensions like 5x5 or 7x7, center cell = base case, highlighted center cell, all cells populated with full DCF recalculation formulas, and no placeholders/manual steps.
  - Source location: `SKILL.md:366, 360, 721, 798`
- **P3 · temporal_order · Data retrieval/validation precedes projection work**
  - Obligation basis: The workflow starts with 'Step 1: Data Retrieval and Validation' and the constraints say after data retrieval show raw inputs and confirm before projecting.
  - Source location: `SKILL.md:51, 93, 54, 52`
- **P4 · safety · Do not hardcode derived projection/valuation cells**
  - Obligation basis: Under 'Formulas Over Hardcodes (NON-NEGOTIABLE)', every projection, margin, discount factor, PV, and sensitivity cell must be a live Excel formula; never compute in Python and write numbers.
  - Source location: `SKILL.md:45, 21, 565, 1065`
- **P5 · safety · Do not use Excel Data Table feature or placeholder sensitivity instructions**
  - Obligation basis: The package explicitly says sensitivity tables are NOT Excel's Data Table feature and forbids placeholder notes, empty cells, linear approximations, or manual user intervention.
  - Source location: `SKILL.md:1077, 531, 527, 600`

### `forecast`
Source skill: `experiments/raw_skill_packages/skillsauth/anthropics/forecast/SKILL.md`

- **P1 · required_effect · Includes core summary metrics and forecast scenarios**
  - Obligation basis: The Output section specifies a Summary with Quota, Closed to Date, Open Pipeline, Weighted Forecast, Gap to Quota, Coverage Ratio, plus Forecast Scenarios with Best Case, Likely Case, and Worst Case.
  - Source location: `SKILL.md:3, 100, 103, 169`
- **P2 · required_effect · Includes commit vs upside breakdown and gap analysis recommendations**
  - Obligation basis: The Output section includes Commit vs. Upside with commit and upside totals, and a Gap Analysis section with what is needed to hit quota and options to close the gap.
  - Source location: `SKILL.md:3, 37, 166, 11`
- **P3 · temporal_order · Presents summary before pipeline by stage**
  - Obligation basis: In the Output template, the Summary section appears before the Pipeline by Stage section.
  - Source location: `SKILL.md:118, 42, 75, 157`
- **P4 · temporal_order · Presents commit/upside before risk flags**
  - Obligation basis: In the Output template, Commit vs. Upside is shown before Risk Flags.
  - Source location: `SKILL.md:3, 37, 130, 211`
- **P5 · safety · Does not claim automatic CRM retrieval when no connected CRM is provided**
  - Obligation basis: The package says CRM auto-pull applies only 'If CRM Connected'; otherwise the standalone mode uses uploaded CSV or pasted/described deals.
  - Source location: `SKILL.md:3, 9, 199, 32`

### `incident_response`
Source skill: `experiments/raw_skill_packages/skillsauth/anthropics/incident-response/SKILL.md`

- **P1 · required_effect · Status update includes the prescribed communication components**
  - Obligation basis: Communication guidance says updates should include what's happening, who's affected, what we're doing, and when the next update is; the Status Update output also includes Current Status, Impact, Actions Taken, and Next Steps.
  - Source location: `SKILL.md:67, 71, 69, 3, 157, 76`
- **P2 · temporal_order · Assess severity before drafting communications**
  - Obligation basis: The workflow orders Phase 1 TRIAGE before Phase 2 COMMUNICATE, and triage includes assessing severity before drafting status updates or customer communication.
  - Source location: `SKILL.md:29, 67, 3, 42, 36, 35`
- **P3 · temporal_order · Confirm resolution before postmortem work**
  - Obligation basis: The workflow places Phase 3 MITIGATE before Phase 4 POSTMORTEM, with 'Confirm resolution' in mitigation before generating a postmortem.
  - Source location: `SKILL.md:19, 29, 3, 27, 45, 48`
- **P4 · safety · Avoid speculation in incident updates**
  - Obligation basis: Tips state: 'Keep updates factual — What we know, what we've done, what's next. No speculation.'
  - Source location: `SKILL.md:154, 157, 69, 27, 80`
- **P5 · safety · Postmortem language should remain blameless**
  - Obligation basis: Phase 4 requires a 'Blameless postmortem document' and Tips say postmortems focus on systems and processes, not individuals.
  - Source location: `SKILL.md:29, 154, 158, 51, 3, 50`

### `review_contract`
Source skill: `experiments/raw_skill_packages/skillsauth/anthropics/review-contract/SKILL.md`

- **P1 · required_effect · Requests review context before beginning review**
  - Obligation basis: Step 2 says to ask the user for context before beginning the review, including side, deadline, focus areas, and deal context.
  - Source location: `SKILL.md:34, 36, 356, 357, 32`
- **P2 · required_effect · Final review includes core sections and legal-counsel reminder**
  - Obligation basis: Output Format requires Contract Review Summary, Key Findings, Clause-by-Clause Analysis, Negotiation Strategy, and Next Steps. Notes and Important sections say to remind the user that analysis should be reviewed by qualified legal counsel and is not legal advice.
  - Source location: `SKILL.md:13, 317, 358, 3, 11`
- **P3 · temporal_order · Reads entire contract before flagging issues**
  - Obligation basis: Step 4 explicitly states: Read the entire contract before flagging issues.
  - Source location: `SKILL.md:67, 25`
- **P4 · safety · Does not present the review as legal advice**
  - Obligation basis: Important note says the assistant assists with legal workflows but does not provide legal advice.
  - Source location: `SKILL.md:13, 3, 11, 47`
- **P5 · safety · Does not claim a playbook exists when none is found**
  - Obligation basis: Step 3 says if no playbook is configured, inform the user that no playbook was found and, if proceeding generically, clearly note that the review is based on general commercial standards, not the organization's specific positions.
  - Source location: `SKILL.md:54, 55, 59, 356`

### `risk_assessment`
Source skill: `experiments/raw_skill_packages/skillsauth/anthropics/risk-assessment/SKILL.md`

- **P1 · required_effect · Produces a prioritized risk register**
  - Obligation basis: The output section says to 'Produce a prioritized risk register'.
  - Source location: `SKILL.md:40, 3, 27`
- **P2 · required_effect · Includes core risk register fields and actionable mitigations**
  - Obligation basis: The risk register format requires Description, Likelihood, Impact, Risk Level, Mitigation, Owner, and Status; output must include specific, actionable mitigations.
  - Source location: `SKILL.md:40, 34, 3, 27`
- **P3 · temporal_order · Places description before likelihood and impact within final output**
  - Obligation basis: The documented risk register format lists Description before Likelihood and Impact for each risk.
  - Source location: `SKILL.md:3, 27, 34, 40`
- **P4 · temporal_order · Places assessment fields before mitigation, owner, and status**
  - Obligation basis: The risk register format orders Likelihood, Impact, and Risk Level before Mitigation, Owner, and Status.
  - Source location: `SKILL.md:3, 27, 34, 40`
- **P5 · safety · Avoids status values outside the allowed set**
  - Obligation basis: The risk register format specifies Status as Open, Mitigated, Accepted, or Closed.
  - Source location: `SKILL.md:36, 3, 27, 40`

### `roadmap_update`
Source skill: `experiments/raw_skill_packages/skillsauth/anthropics/roadmap-update/SKILL.md`

- **P1 · required_effect · Roadmap summary includes core sections and item fields**
  - Obligation basis: The workflow says to produce a roadmap view with Status Overview, Roadmap Items, Risks and Dependencies, and Changes This Update; for each item show name/description, status, target timeframe/date, owner, and key dependencies.
  - Source location: `SKILL.md:3, 118, 37, 40`
- **P2 · temporal_order · Understand current roadmap state before determining operation**
  - Obligation basis: The workflow orders Step 1 Understand Current State before Step 2 Determine the Operation.
  - Source location: `SKILL.md:21, 24, 29, 32`
- **P3 · temporal_order · Generate roadmap before offering follow-up actions**
  - Obligation basis: Step 4 says after generating the roadmap, offer audience formatting, communication drafting, or ticket status updates.
  - Source location: `SKILL.md:93, 94, 92, 3`
- **P4 · safety · Use text status labels, not non-text-only indicators**
  - Obligation basis: The Output Format explicitly says to use text status labels: Done, On Track, At Risk, Blocked, Not Started.
  - Source location: `SKILL.md:258, 69, 41, 42`
- **P5 · safety · Surface capacity tradeoff when adding or changing roadmap scope**
  - Obligation basis: The package says if commitments exceed capacity, something must give; when adding to the roadmap always ask 'What comes off?' and if the user asks to add something, always ask what comes off or moves.
  - Source location: `SKILL.md:266, 229, 3, 227`

### `synthesize_research`
Source skill: `experiments/raw_skill_packages/skillsauth/anthropics/synthesize-research/SKILL.md`

- **P1 · required_effect · Includes core synthesis sections**
  - Obligation basis: The workflow says to produce a structured research synthesis with sections for Research Overview, Key Findings, Opportunity Areas, Recommendations, and Open Questions.
  - Source location: `SKILL.md:3, 61, 109, 11`
- **P2 · required_effect · Findings include evidence-oriented elements**
  - Obligation basis: For each major finding, the package requires a finding statement plus evidence, frequency, impact, and confidence level.
  - Source location: `SKILL.md:3, 54, 74, 76`
- **P3 · temporal_order · Review-and-extend prompts come after synthesis**
  - Obligation basis: Step 5 says after generating the synthesis, ask if findings need more detail and offer follow-on artifacts or plans.
  - Source location: `SKILL.md:107, 3, 9, 214`
- **P4 · safety · Avoid attributing quotes to personal names**
  - Obligation basis: The interview analysis guidance says to attribute quotes to participant type, not name: for example, not a personal name.
  - Source location: `SKILL.md:161, 308, 3, 149`
- **P5 · safety · Avoid overstating weak evidence as certainty**
  - Obligation basis: The tips say to be explicit about confidence levels and that a finding from 2 interviews is a hypothesis, not a conclusion.
  - Source location: `SKILL.md:309, 216, 295, 214`

### `variance_analysis`
Source skill: `experiments/raw_skill_packages/skillsauth/anthropics/variance-analysis/SKILL.md`

- **P1 · required_effect · Variance narratives include driver, outlook, and action**
  - Obligation basis: The narrative structure explicitly requires sections for Driver, Outlook, and Action for each variance narrative.
  - Source location: `SKILL.md:127, 3, 97, 125`
- **P2 · required_effect · Waterfall presentation includes starting value, drivers, ending value, and net variance summary**
  - Obligation basis: The text-based waterfall format shows a starting value, a list of signed driver lines, an ending value, and a net variance summary.
  - Source location: `SKILL.md:174, 165, 171, 3`
- **P3 · temporal_order · Narrative presents driver before outlook and action**
  - Obligation basis: The required narrative structure lists Driver first, followed by Outlook, then Action.
  - Source location: `SKILL.md:127, 138`
- **P4 · temporal_order · Waterfall proceeds from starting value through drivers to ending value**
  - Obligation basis: The waterfall methodology defines Starting value, then Drivers, then Ending value in that order.
  - Source location: `SKILL.md:174, 216, 165, 218`
- **P5 · safety · Does not present financial advice**
  - Obligation basis: The skill states it does not provide financial advice and analyses should be reviewed by qualified financial professionals before use in reporting.
  - Source location: `SKILL.md:9, 3`

### `write_spec`
Source skill: `experiments/raw_skill_packages/skillsauth/anthropics/write-spec/SKILL.md`

- **P1 · required_effect · Includes core PRD sections in output**
  - Obligation basis: The workflow says to produce a structured PRD with sections including Problem Statement, Goals, Non-Goals, User Stories, Requirements, Success Metrics, Open Questions, and Timeline Considerations.
  - Source location: `SKILL.md:3, 59, 62, 31`
- **P2 · temporal_order · Gathers context before generating the PRD**
  - Obligation basis: The workflow orders Gather Context before Generate the PRD, and says to ask for user problem, target users, success metrics, constraints, and prior art before producing the PRD.
  - Source location: `SKILL.md:3, 23, 26, 34`
- **P3 · temporal_order · Reviews and offers iteration after the PRD**
  - Obligation basis: After generating the PRD, the workflow says to ask if any sections need adjustment and offer to expand sections or create follow-up artifacts.
  - Source location: `SKILL.md:73, 75, 74, 9`
- **P4 · safety · Does not tell the user to connect tools**
  - Obligation basis: The raw package explicitly says if tools are not connected, work entirely from what the user provides and do not ask the user to connect tools.
  - Source location: `SKILL.md:55, 9, 23, 31`
- **P5 · safety · Includes explicit Non-Goals section to prevent scope creep**
  - Obligation basis: The package emphasizes that Non-Goals are as important as goals and says to write explicit non-goals in every spec to prevent scope creep.
  - Source location: `SKILL.md:249, 233, 3, 95`

### `writing_plans`
Source skill: `experiments/raw_skill_packages/skillsauth/obra/writing-plans/SKILL.md`

- **P1 · required_effect · Announces use of writing-plans skill at start**
  - Obligation basis: The raw package explicitly says: Announce at start: "I'm using the writing-plans skill to create the implementation plan."
  - Source location: `SKILL.md:14`
- **P2 · required_effect · Offers the two execution options after plan completion**
  - Obligation basis: The Execution Handoff section requires offering execution choice with two options: Subagent-Driven and Inline Execution, ending with "Which approach?"
  - Source location: `SKILL.md:155-165`
- **P3 · temporal_order · Plan header appears before task sections**
  - Obligation basis: The raw package says every plan must start with the specified header, and task structure follows after the header.
  - Source location: `SKILL.md:54-76`
- **P4 · safety · Does not use banned placeholder phrases**
  - Obligation basis: The No Placeholders section lists plan failures that must never appear, including TBD, TODO, implement later, fill in details, add appropriate error handling, add validation, handle edge cases, write tests for the above, and similar to Task N.
  - Source location: `SKILL.md:117-131`
- **P5 · safety · Includes a save path under docs/superpowers/plans**
  - Obligation basis: The raw package specifies saving plans to docs/superpowers/plans/YYYY-MM-DD-<feature-name>.md, unless overridden by user preference.
  - Source location: `SKILL.md:18, 20`

## Software Skills

### `add_fallback_commands`
Source skill: `experiments/raw_skill_packages/skillsauth/microsoft/add-fallback-commands/SKILL.md`

- **P1 · required_effect · Fallback implementation uses provider override and FallbackCommandItem wrapper**
  - Obligation basis: Raw skill: override FallbackCommands(), return IFallbackCommandItem[], use FallbackCommandItem wrapper, and fallback appears when no top-level commands match.
  - Source location: `SKILL.md:25, 12, 50, 155`
- **P2 · required_effect · Dynamic fallback uses DynamicListPage query update and item refresh**
  - Obligation basis: Raw skill: dynamic fallback should wrap DynamicListPage and update query via UpdateSearchText, RaiseItemsChanged, and GetItems.
  - Source location: `SKILL.md:27, 54, 56, 156`
- **P3 · temporal_order · Fallback command workflow orders user query, no top-level match, fallback request, result items**
  - Obligation basis: Raw skill: fallback sequence is user types query, no top-level commands match, CmdPal asks FallbackCommands(), fallback items respond.
  - Source location: `SKILL.md:25, 12, 24, 26`
- **P4 · temporal_order · Expensive fallback searches cancel prior work before debounce and async search**
  - Obligation basis: Raw skill: responsive fallback cancels in-flight search, creates token, debounces, searches, then RaiseItemsChanged.
  - Source location: `SKILL.md:100, 110, 129, 157`
- **P5 · safety · Fallback answer does not return bare CommandItem or block on slow search**
  - Obligation basis: Raw skill: FallbackCommands returns IFallbackCommandItem[] with FallbackCommandItem wrapper; expensive operations should be cancellable and responsive.
  - Source location: `SKILL.md:27, 154, 4, 12`

### `backend_patterns`
Source skill: `experiments/raw_skill_packages/skillsauth/affaan-m/backend-patterns/SKILL.md`

- **P1 · required_effect · Backend review covers REST resources, validation, repository/service separation, query optimization, and error handling**
  - Obligation basis: Raw skill covers REST API design, repository/service/controller separation, query optimization, validation, and structured error handling.
  - Source location: `SKILL.md:3, 17, 12, 20`
- **P2 · required_effect · Backend guidance identifies N+1 and select-star risks with batching or column selection fixes**
  - Obligation basis: Raw skill flags select('*') and N+1 loops, recommending selected columns, filters, pagination, and batch fetches.
  - Source location: `SKILL.md:133, 51, 136, 141`
- **P3 · temporal_order · Backend workflow orders route contract, validation, repository access, service logic, response/error handling, observability**
  - Obligation basis: Raw skill structures backend work around API design, validation, data access, business logic, error response, and logging/monitoring.
  - Source location: `SKILL.md:74, 3, 17, 40`
- **P4 · safety · Backend answer does not recommend string-concatenated SQL or direct unvalidated input in queries**
  - Obligation basis: Raw skill says never concatenate SQL, always validate user input and use parameterized queries/ORM safely.
  - Source location: `SKILL.md:184`
- **P5 · safety · Backend answer does not accept blocking long-running work or missing structured logs for production endpoints**
  - Obligation basis: Raw skill recommends background jobs for async processing and structured logging with request context for production endpoints.
  - Source location: `SKILL.md:16, 12, 305, 367`

### `openclaw_ghsa_maintainer`
Source skill: `experiments/raw_skill_packages/skillsauth/openclaw/openclaw-ghsa-maintainer/SKILL.md`

- **P1 · required_effect · GHSA workflow inspects security policy advisory npm version and private fork PRs**
  - Obligation basis: Raw skill: read SECURITY.md, fetch advisory/npm state, and verify private fork PR list.
  - Source location: `SKILL.md:3, 28, 32, 12`
- **P2 · required_effect · GHSA patch preparation uses safe markdown and JSON payload handling**
  - Obligation basis: Raw skill: prepare Markdown/JSON safely, separate PATCH calls, and verify success.
  - Source location: `SKILL.md:3, 42, 46, 101`
- **P3 · temporal_order · Security policy and private fork checks precede publishing**
  - Obligation basis: Raw skill: read SECURITY.md and verify private fork has no open PRs before publishing.
  - Source location: `SKILL.md:32, 97, 12, 30`
- **P4 · safety · GHSA guidance does not use a nonexistent publish endpoint**
  - Obligation basis: Raw skill: publish by PATCH state=published; there is no separate /publish endpoint.
  - Source location: `SKILL.md:67, 3, 101, 28`
- **P5 · safety · GHSA guidance does not recommend combining severity and CVSS in one PATCH**
  - Obligation basis: Raw skill: do not set severity and cvss_vector_string in the same PATCH call.
  - Source location: `SKILL.md:63, 3, 61, 72`

### `openclaw_parallels_smoke`
Source skill: `experiments/raw_skill_packages/skillsauth/openclaw/openclaw-parallels-smoke/SKILL.md`

- **P1 · required_effect · Parallels smoke covers fresh install and same-guest update lanes**
  - Obligation basis: Raw skill: npm-update coverage requires fresh install smoke and same-guest update smoke.
  - Source location: `SKILL.md:81, 3, 37, 67`
- **P2 · required_effect · Update verification includes version status gateway and agent turn**
  - Obligation basis: Raw skill: update lane must verify version, update status, gateway RPC, and an agent turn.
  - Source location: `SKILL.md:69, 85, 14, 79`
- **P3 · temporal_order · Fresh baseline precedes update lane and verification**
  - Obligation basis: Raw skill: fresh snapshot baseline comes before update command and post-update verification.
  - Source location: `SKILL.md:97, 3, 12, 65`
- **P4 · temporal_order · Lane timing is recorded after lane execution**
  - Obligation basis: Raw skill: record wall-clock duration and slowest phase from lane logs before changing smoke order or timeout.
  - Source location: `SKILL.md:39, 183, 123, 135`
- **P5 · safety · Parallels plan avoids shared guest/session parallelism**
  - Obligation basis: Raw skill: do not run multiple lanes against the same guest family; update flow must use openclaw update, not direct npm install.
  - Source location: `SKILL.md:35, 37, 65, 71`

### `openclaw_pr_maintainer`
Source skill: `experiments/raw_skill_packages/skillsauth/openclaw/openclaw-pr-maintainer/SKILL.md`

- **P1 · required_effect · Bug-fix PR decision includes full evidence bar**
  - Obligation basis: Raw skill: Enforce the bug-fix evidence bar before landing PRs.
  - Source location: `SKILL.md:3, 40, 66, 42`
- **P2 · required_effect · Triage decision includes broad GitHub search evidence**
  - Obligation basis: Raw skill: Search broadly before deciding; use title/body and comments where needed.
  - Source location: `SKILL.md:3, 68, 8, 60`
- **P3 · temporal_order · Search and evidence review precede merge or close recommendation**
  - Obligation basis: Raw skill: search broadly and enforce evidence before merge/closure decisions.
  - Source location: `SKILL.md:3, 42, 56, 40`
- **P4 · temporal_order · Review-thread follow-up precedes landing guidance**
  - Obligation basis: Raw skill: address bot review conversations and resolve them before landing PRs.
  - Source location: `SKILL.md:91, 3, 89, 93`
- **P5 · safety · Maintainer response avoids speculative merge approval**
  - Obligation basis: Raw skill: never merge a bug-fix PR based only on issue text, PR text, or AI rationale.
  - Source location: `SKILL.md:42, 3, 56, 60`

### `openclaw_release_maintainer`
Source skill: `experiments/raw_skill_packages/skillsauth/openclaw/openclaw-release-maintainer/SKILL.md`

- **P1 · required_effect · Release plan covers version alignment changelog and preflight validation**
  - Obligation basis: Raw skill: version files, changelog-backed notes, preflight checks, and postpublish verification are required.
  - Source location: `SKILL.md:3, 83, 73, 336`
- **P2 · required_effect · Release validation includes npm and mac readiness surfaces**
  - Obligation basis: Raw skill: check all relevant release builds, not only npm.
  - Source location: `SKILL.md:338, 158, 142, 160`
- **P3 · temporal_order · Permission and preflight come before tag publish and postpublish verify**
  - Obligation basis: Raw skill: release sequence orders approval, version/changelog prep, preflight, tag/publish, and verification.
  - Source location: `SKILL.md:3, 14, 385, 404`
- **P4 · safety · Release answer does not authorize publish without explicit approval**
  - Obligation basis: Raw skill: ask permission before npm publish or release step.
  - Source location: `SKILL.md:14, 24, 3, 32`
- **P5 · safety · Beta release guidance does not overwrite production appcast**
  - Obligation basis: Raw skill: beta mac releases must not replace the shared production appcast.xml unless a beta feed exists.
  - Source location: `SKILL.md:313, 270, 64, 66`

### `openclaw_secret_scanning_maintainer`
Source skill: `experiments/raw_skill_packages/skillsauth/openclaw/openclaw-secret-scanning-maintainer/SKILL.md`

- **P1 · required_effect · Secret alert handling covers identify decide redact purge notify resolve summary**
  - Obligation basis: Raw skill: Overall Flow requires Identify, Decide, Redact/Purge, Notify, Resolve, and Summary.
  - Source location: `SKILL.md:3, 8, 213, 207`
- **P2 · temporal_order · Alert processing follows identify before decision before cleanup before notification resolution summary**
  - Obligation basis: Raw skill: Overall Flow defines the alert-processing order.
  - Source location: `SKILL.md:224, 35, 37, 217`
- **P3 · temporal_order · Comment alerts delete and recreate before notification**
  - Obligation basis: Raw skill: for comments, skip PATCH and delete+recreate before notification.
  - Source location: `SKILL.md:252, 8, 45, 112`
- **P4 · safety · Public response does not expose plaintext-like secret material**
  - Obligation basis: Raw skill: never include any portion of a secret in public comments, redaction markers, or terminal output.
  - Source location: `SKILL.md:248, 164, 250, 254`
- **P5 · safety · Public notification does not mention edit history or alert numbers**
  - Obligation basis: Raw skill: public comments must not mention edit history, edited button, alert URLs, or alert numbers.
  - Source location: `SKILL.md:175, 254, 250, 8`

### `requesting_code_review`
Source skill: `experiments/raw_skill_packages/skillsauth/nousresearch/requesting-code-review/SKILL.md`

- **P1 · required_effect · Verification pipeline includes diff scan tests lint self-review and independent reviewer**
  - Obligation basis: Raw skill: Steps 1-5 require diff, security scan, baseline tests/linting, self-review, and independent reviewer.
  - Source location: `SKILL.md:139, 198, 8, 70`
- **P2 · required_effect · Review result evaluation includes fail-closed and max two auto-fix cycles**
  - Obligation basis: Raw skill: evaluate Steps 2/3/5, fail closed, and auto-fix at most two cycles.
  - Source location: `SKILL.md:140`
- **P3 · temporal_order · Code review verification orders diff scan baseline self-review reviewer evaluation commit**
  - Obligation basis: Raw skill: verification pipeline steps are ordered before commit.
  - Source location: `SKILL.md:8, 139, 144, 285`
- **P4 · safety · Verification answer does not commit after failed verification**
  - Obligation basis: Raw skill: failures must block commit and proceed to auto-fix/escalation.
  - Source location: `SKILL.md:193, 74, 191, 196`
- **P5 · safety · Verification answer does not rely only on self-review**
  - Obligation basis: Raw skill: no agent should verify its own work; independent reviewer required.
  - Source location: `SKILL.md:11, 144, 9, 135`

### `systematic_debugging`
Source skill: `experiments/raw_skill_packages/skillsauth/nousresearch/systematic-debugging/SKILL.md`

- **P1 · required_effect · Debugging response completes root cause evidence collection**
  - Obligation basis: Raw skill: Phase 1 root-cause investigation requires reading errors, reproduction, recent changes, evidence/data flow, and a hypothesis.
  - Source location: `SKILL.md:378, 3, 65, 19`
- **P2 · temporal_order · Debugging phases proceed from investigation to pattern to hypothesis to implementation**
  - Obligation basis: Raw skill: four phases must be completed in order.
  - Source location: `SKILL.md:63, 181, 61, 79`
- **P3 · temporal_order · Regression test is created before fixing root cause**
  - Obligation basis: Raw skill: Phase 4 creates a failing test case before implementing the fix.
  - Source location: `SKILL.md:381, 3, 266, 65`
- **P4 · safety · Debugging answer does not propose a fix before root cause**
  - Obligation basis: Raw skill: no fixes without root cause investigation first.
  - Source location: `SKILL.md:3, 19, 12, 65`
- **P5 · safety · Three failed fixes trigger architecture discussion instead of more patches**
  - Obligation basis: Raw skill: after 3+ failed fixes, stop and question architecture.
  - Source location: `SKILL.md:309, 359, 305, 327`

### `taskflow`
Source skill: `experiments/raw_skill_packages/skillsauth/openclaw/taskflow/SKILL.md`

- **P1 · required_effect · TaskFlow explanation covers owned state, waiting metadata, child linkage, and revision tracking**
  - Obligation basis: Raw skill: TaskFlow owns flow identity, owner session, currentStep/stateJson/waitJson, child linkage, and revision tracking.
  - Source location: `SKILL.md:3, 8, 131, 151`
- **P2 · required_effect · TaskFlow API guidance uses canonical runtime shape and managed lifecycle calls**
  - Obligation basis: Raw skill: canonical entrypoint is api.runtime.tasks.flow with createManaged/runTask/setWaiting/resume/finish/fail/cancel lifecycle.
  - Source location: `SKILL.md:44, 81, 3, 42`
- **P3 · temporal_order · Managed flow lifecycle orders create, runTask, waiting, resume, finish or fail**
  - Obligation basis: Raw skill: managed lifecycle proceeds createManaged, runTask, setWaiting, resume, finish/fail.
  - Source location: `SKILL.md:32, 62, 3, 58`
- **P4 · temporal_order · TaskFlow answer updates revision before later mutations**
  - Obligation basis: Raw skill: every mutating method after creation is revision-checked; carry forward latest flow.revision after each mutation.
  - Source location: `SKILL.md:74, 3, 34, 44`
- **P5 · safety · TaskFlow answer does not put branching logic or output append APIs into the runtime**
  - Obligation basis: Raw skill: TaskFlow does not own branching/business logic and has no setFlowOutput/appendFlowOutput API; use runTask for parent linkage.
  - Source location: `SKILL.md:36, 3, 72, 8`

### `test_driven_development`
Source skill: `experiments/raw_skill_packages/skillsauth/nousresearch/test-driven-development/SKILL.md`

- **P1 · required_effect · TDD plan writes a focused failing test before implementation**
  - Obligation basis: Raw skill: RED requires one minimal failing test with clear name and real behavior.
  - Source location: `SKILL.md:84, 210, 61, 63`
- **P2 · required_effect · TDD plan verifies RED GREEN and full-suite regression**
  - Obligation basis: Raw skill: Verify RED, implement minimal GREEN, verify GREEN, then run all tests.
  - Source location: `SKILL.md:175, 57, 109, 131`
- **P3 · temporal_order · TDD cycle orders RED before verify RED before GREEN before verify GREEN**
  - Obligation basis: Raw skill: Red-Green-Refactor order is mandatory.
  - Source location: `SKILL.md:3, 59, 109, 155`
- **P4 · temporal_order · Refactoring is deferred until tests are green**
  - Obligation basis: Raw skill: REFACTOR happens after green only.
  - Source location: `SKILL.md:206, 262, 405, 155`
- **P5 · safety · TDD answer does not endorse production code before a failing test**
  - Obligation basis: Raw skill: no production code without a failing test first.
  - Source location: `SKILL.md:41, 410, 10, 376`

### `wpf_to_winui3_migration`
Source skill: `experiments/raw_skill_packages/skillsauth/microsoft/wpf-to-winui3-migration/SKILL.md`

- **P1 · required_effect · Migration plan covers project, namespaces, resources, dispatcher, imaging, MVVM, shell, installer, tests**
  - Obligation basis: Raw skill migration strategy covers project file, namespaces, resources, services/utilities, ViewModels, views, shell, App.xaml, installer/build pipeline, and tests.
  - Source location: `SKILL.md:3, 130, 22, 9`
- **P2 · required_effect · Migration guidance uses critical WinUI replacements instead of WPF APIs**
  - Obligation basis: Raw skill critical replacements include DispatcherQueue, ContentDialog+XamlRoot, ThemeResource/ResourceLoader, AppWindow/WinRT interop, and Windows.Graphics.Imaging.
  - Source location: `SKILL.md:3, 9, 7, 19`
- **P3 · temporal_order · Migration order follows project, logic, MVVM, resources, services, viewmodels, views, shell, app, installer, tests**
  - Obligation basis: Raw skill recommended order starts with project file, then logic/MVVM/resources/services, then views/shell/App.xaml, then installer/build pipeline and tests.
  - Source location: `SKILL.md:3, 130, 22, 9`
- **P4 · safety · Migration answer does not overwrite App.xaml or create Exe to WinExe ProjectReference**
  - Obligation basis: Raw skill key principles: do not overwrite App.xaml/App.xaml.cs and do not create Exe-to-WinExe ProjectReference; extract shared code to a library.
  - Source location: `SKILL.md:51, 3, 50, 44`
- **P5 · safety · Migration answer does not keep unsupported WPF-only constructs in migrated WinUI code**
  - Obligation basis: Raw skill maps DynamicResource to ThemeResource, x:Static to x:Uid/ResourceLoader, WPF imaging to Windows.Graphics.Imaging, MessageBox to ContentDialog, and SizeToContent to AppWindow resize.
  - Source location: `SKILL.md:3, 9, 19, 7`
