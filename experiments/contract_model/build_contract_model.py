#!/usr/bin/env python3
"""Build a contract-based skill model S=(T,C,R,F) from a skill package."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple


EXPERIMENTS_DIR = Path(__file__).resolve().parents[1]
if str(EXPERIMENTS_DIR) not in sys.path:
    sys.path.insert(0, str(EXPERIMENTS_DIR))

from common import (  # noqa: E402
    GPTJsonRunner,
    choose_nonempty,
    collapse_ws,
    collect_text_files,
    dump_json,
    load_json,
    normalize_slug,
)


CONTRACT_TYPES = ["trigger", "context", "required", "forbidden"]
CONTRACT_TYPE_TO_SET = {
    "trigger": "T",
    "context": "C",
    "required": "R",
    "forbidden": "F",
}
ROOT_SECTION_TITLES = {
    "role",
    "task",
    "methodology",
    "output format",
    "key instructions",
    "success criteria",
    "critical final instructions",
    "critical instructions",
}
CHECKLIST_CATEGORIES = [
    "trigger",
    "workflow",
    "context_inspection",
    "deliverable",
    "content_structure",
    "quality_constraint",
    "execution_constraint",
    "forbidden",
]


def contract_model_schema() -> Dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["contracts"],
        "properties": {
            "contracts": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["type", "scope", "condition", "evidence", "source_spans"],
                    "properties": {
                        "type": {"type": "string", "enum": CONTRACT_TYPES},
                        "scope": {"type": "string"},
                        "condition": {"type": "string"},
                        "evidence": {"type": "array", "items": {"type": "string"}},
                        "source_spans": {"type": "array", "items": {"type": "string"}},
                    },
                },
            }
        },
    }


def contract_subset_schema(contract_type: str) -> Dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["contracts"],
        "properties": {
            "contracts": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["type", "scope", "condition", "evidence", "source_spans"],
                    "properties": {
                        "type": {"type": "string", "enum": [contract_type]},
                        "scope": {"type": "string"},
                        "condition": {"type": "string"},
                        "evidence": {"type": "array", "items": {"type": "string"}},
                        "source_spans": {"type": "array", "items": {"type": "string"}},
                    },
                },
            }
        },
    }


def checklist_schema() -> Dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["items"],
        "properties": {
            "items": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["category", "proposed_type", "clause", "observable_test", "evidence", "source_spans"],
                    "properties": {
                        "category": {"type": "string", "enum": CHECKLIST_CATEGORIES},
                        "proposed_type": {"type": "string", "enum": CONTRACT_TYPES},
                        "clause": {"type": "string"},
                        "observable_test": {"type": "string"},
                        "evidence": {"type": "array", "items": {"type": "string"}},
                        "source_spans": {"type": "array", "items": {"type": "string"}},
                    },
                },
            }
        },
    }


def section_heading_info(line: str) -> Tuple[int, str] | None:
    stripped = line.strip()
    if not stripped or stripped.startswith("```"):
        return None
    match = re.match(r"^(#{1,6})\s+(.+?)\s*$", stripped)
    if match:
        return len(match.group(1)), collapse_ws(match.group(2))
    unbolded = re.sub(r"^\*\*(.+?)\*\*$", r"\1", stripped).strip()
    lowered = unbolded.lower().rstrip(":")
    if lowered in ROOT_SECTION_TITLES:
        return 1, unbolded.rstrip(":")
    if re.match(r"^(phase|part)\s+\d+\s*:\s*.+$", unbolded, flags=re.IGNORECASE):
        return 2, collapse_ws(unbolded.rstrip(":"))
    if re.match(r"^(step|stage)\s+\d+\s*:\s*.+$", unbolded, flags=re.IGNORECASE):
        return 3, collapse_ws(unbolded.rstrip(":"))
    if re.match(r"^\*\*(phase|part|step|stage)\s+\d+\s*:\s*.+?\*\*(?:\s*[-:]\s*.+)?$", stripped, flags=re.IGNORECASE):
        normalized = collapse_ws(re.sub(r"\*\*", "", stripped))
        return (3 if normalized.lower().startswith(("step", "stage")) else 2), normalized.rstrip(":")
    if (
        stripped.endswith(":")
        and len(stripped) <= 120
        and not stripped.startswith(("`", "-", "* ", "1. ", "2. ", "3. "))
        and len(stripped.split()) <= 18
    ):
        return 3, collapse_ws(stripped.rstrip(":"))
    return None


def finalize_section_unit(
    units: List[Dict[str, Any]],
    source_path: str,
    title_path: Sequence[str],
    body_lines: Sequence[str],
) -> None:
    cleaned_lines = [line.rstrip() for line in body_lines if line.strip()]
    if len(cleaned_lines) <= 1:
        return
    title_chain = " -> ".join(title_path)
    section_text = "Section: {0}\n{1}".format(title_chain, "\n".join(cleaned_lines))
    units.append(
        {
            "source_path": source_path,
            "text": section_text,
        }
    )


def split_markdown_sections(text: str, source_path: str) -> List[Dict[str, Any]]:
    lines = [line.rstrip() for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    units: List[Dict[str, Any]] = []
    title_stack: List[str] = []
    current_title_path: List[str] = []
    current_lines: List[str] = []
    for raw_line in lines:
        line = raw_line.rstrip()
        heading = section_heading_info(line)
        if heading:
            if current_title_path:
                finalize_section_unit(units, source_path, current_title_path, current_lines)
            level, heading_title = heading
            if level <= 0:
                level = 1
            title_stack = title_stack[: level - 1]
            title_stack.append(heading_title)
            current_title_path = list(title_stack)
            current_lines = [heading_title]
            continue
        if current_title_path:
            current_lines.append(line)
    if current_title_path:
        finalize_section_unit(units, source_path, current_title_path, current_lines)
    if units:
        return units
    flattened = collapse_ws(text)
    if not flattened:
        return []
    return [
        {
            "source_path": source_path,
            "text": "Section: {0}\n{1}".format(Path(source_path).name, flattened),
        }
    ]


def enumerate_section_units(section_units: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    enumerated: List[Dict[str, Any]] = []
    for index, item in enumerate(section_units, start=1):
        enumerated.append(
            {
                "id": "e{0}".format(index),
                "source_path": str(item.get("source_path", "")),
                "text": str(item.get("text", "")),
            }
        )
    return enumerated


def normalize_documents_to_sections(documents: Sequence[Tuple[str, str]]) -> List[Dict[str, Any]]:
    section_units: List[Dict[str, Any]] = []
    for source_path, text in documents:
        section_units.extend(split_markdown_sections(text, source_path))
    return enumerate_section_units(section_units)


def coalesce_documents_by_source(fragments: Sequence[Tuple[str, str]]) -> List[Tuple[str, str]]:
    grouped: Dict[str, List[str]] = {}
    order: List[str] = []
    for source_path, text in fragments:
        if source_path not in grouped:
            grouped[source_path] = []
            order.append(source_path)
        if text.strip():
            grouped[source_path].append(text.strip())
    return [(source_path, "\n".join(grouped[source_path])) for source_path in order if grouped[source_path]]


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="Skill package file, directory, or legacy YAML-like text file.")
    parser.add_argument("--output-dir", required=True, help="Directory where contracts.json and logs are written.")
    parser.add_argument("--skill-id", default="", help="Optional skill id override.")
    parser.add_argument("--skill-name", default="", help="Optional skill name override.")
    parser.add_argument("--description", default="", help="Optional skill description override.")
    parser.add_argument("--timeout-seconds", type=int, default=240)
    return parser.parse_args(argv)


def read_skill_package(input_path: Path, args: argparse.Namespace) -> Dict[str, Any]:
    if input_path.is_dir():
        documents: List[Tuple[str, str]] = []
        for path in collect_text_files(input_path):
            if path.name.lower() == "provenance.json":
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            documents.append((str(path.relative_to(input_path)), text))
        raw_units = normalize_documents_to_sections(documents)
        skill_name = choose_nonempty(args.skill_name, input_path.name)
        return {
            "skill_id": choose_nonempty(args.skill_id, normalize_slug(skill_name)),
            "skill_name": skill_name,
            "description": choose_nonempty(args.description, skill_name),
            "raw_units": raw_units,
        }
    if input_path.suffix.lower() == ".json":
        payload = load_json(input_path)
        return normalize_package_json(payload, args, input_path)
    return normalize_text_file(input_path, args)


def normalize_package_json(payload: Dict[str, Any], args: argparse.Namespace, input_path: Path) -> Dict[str, Any]:
    skill_name = choose_nonempty(args.skill_name, payload.get("skill_name"), payload.get("name"), payload.get("title"), input_path.stem)
    documents: List[Tuple[str, str]] = []
    if isinstance(payload.get("raw_units"), list):
        fragments: List[Tuple[str, str]] = []
        for item in payload["raw_units"]:
            text = str(item.get("text", ""))
            if not text:
                continue
            fragments.append((str(item.get("source_path", "raw_units")), text))
        documents.extend(coalesce_documents_by_source(fragments))
    elif isinstance(payload.get("input_sources"), list):
        fragments = []
        for item in payload["input_sources"]:
            text = str(item.get("text", ""))
            if not text:
                continue
            fragments.append((str(item.get("id", item.get("kind", "input_source"))), text))
        documents.extend(coalesce_documents_by_source(fragments))
    elif isinstance(payload.get("files"), list) or isinstance(payload.get("package_contents"), list):
        for item in payload.get("files", payload.get("package_contents", [])):
            text = str(item.get("text", ""))
            if not text:
                continue
            documents.append((str(item.get("path", "package_content")), text))
    else:
        documents.append((input_path.name, json.dumps(payload, ensure_ascii=True, indent=2)))
    raw_units = normalize_documents_to_sections(documents)
    return {
        "skill_id": choose_nonempty(args.skill_id, payload.get("skill_id"), normalize_slug(skill_name)),
        "skill_name": skill_name,
        "description": choose_nonempty(args.description, payload.get("description"), payload.get("summary"), skill_name),
        "raw_units": raw_units,
    }


def normalize_text_file(path: Path, args: argparse.Namespace) -> Dict[str, Any]:
    text = path.read_text(encoding="utf-8", errors="replace")
    units = normalize_documents_to_sections([(path.name, text)])
    skill_name = choose_nonempty(args.skill_name, extract_yaml_scalar(text, "skill_name"), path.stem)
    return {
        "skill_id": choose_nonempty(args.skill_id, extract_yaml_scalar(text, "skill_id"), normalize_slug(skill_name)),
        "skill_name": skill_name,
        "description": choose_nonempty(
            args.description,
            extract_yaml_description(text),
            extract_yaml_scalar(text, "description"),
            skill_name,
        ),
        "raw_units": units,
    }


def extract_yaml_scalar(text: str, key: str) -> str:
    match = re.search(r"(?m)^\s*{0}\s*:\s*(.+?)\s*$".format(re.escape(key)), text)
    if not match:
        return ""
    return match.group(1).strip().strip("\"'")


def extract_yaml_description(text: str) -> str:
    match = re.search(r"(?ms)^description:\s*>\s*\n(.*?)(?=^[a-zA-Z_]+:|\Z)", text)
    if not match:
        return ""
    lines = [line.strip() for line in match.group(1).splitlines() if line.strip()]
    return collapse_ws(" ".join(lines))


def construction_prompt(package: Dict[str, Any]) -> str:
    raw_units = "\n".join("[{0}] {1}".format(item["id"], item["text"]) for item in prompt_units(package))
    return """
You are constructing a SkillGauge contract model from a semi-structured skill specification.

Goal:
Derive S=(T,C,R,F), a set of observable behavioral contracts.

Fixed protocol:
1. Keep only normative clauses that specify when the skill applies, what context must be inspected or respected, what outputs or checks are required, or what behavior is forbidden.
2. Split compound clauses only when the resulting parts are independently testable from observable evidence.
3. Assign exactly one type using priority: trigger > forbidden > required > context.
4. Normalize each item as (type, scope, condition, evidence).
5. Do not infer hidden workflows, latent reasoning steps, or unstated intentions.
6. Discard clauses that cannot be judged from observable execution evidence.

Type definitions:
- trigger: when the skill should activate, including task intent, cues, or prerequisites.
- forbidden: prohibited action, omission, shortcut, or environment violation.
- required: mandatory output, check, or externally visible behavior.
- context: remaining normative obligations to inspect, use, preserve, or respect evidence, files, logs, repository context, or execution constraints.

Normalization rules:
- condition must express exactly one independently testable obligation.
- scope should be explicit if the obligation applies only to some task situations; otherwise use a global skill scope.
- evidence must be observable, e.g. tool calls, file reads, file writes, validation actions, or final response text.
- If a clause is primarily satisfied or violated by whether deliverable files exist or what sections they contain, include evidence channels such as created files or file content, not only tool-call traces.
- When the specification lists commands, treat the default obligation as the observable analysis goal those commands are intended to achieve, not exact command-string compliance.
- Only keep exact command-string compliance as a contract if the specification explicitly requires that precise command, tool, or syntax for semantic reasons rather than as an example workflow.
- Treat platform-adapted equivalents (for example, shell vs PowerShell variants) as satisfying the same workflow obligation if they obtain the same observable evidence.
- For structured skills, keep separately testable obligations about:
  - each named deliverable,
  - where deliverables must be created,
  - which tools or channels must be used instead of forbidden alternatives,
  - required sections or content dimensions inside each deliverable,
  - mandated command execution and analysis steps,
  - evidence-grounding expectations for claims.
- When the specification contains imperative workflow instructions such as "execute these commands", "use semantic search", "analyze the output before proceeding", or "execute additional commands as needed", retain them if they can be judged from observable logs or produced artifacts.
- Prefer contract conditions such as "obtain contributor statistics from repository history" or "analyze seasonal activity patterns from git history" over "run command X exactly as written", unless exact syntax is itself part of the requirement.
- When the specification contains quality constraints such as "be specific", "focus on the people behind the code", or "support claims with git data", retain them if they are observable from the final written outputs.

Worked examples:
Example A specification:
"Use this skill when the user asks to fix a failing test. First inspect the failing test output and relevant source files. Provide a patch and explain the root cause. Do not modify unrelated files."
Example A output:
- (trigger, bug-fixing requests with failing tests, skill applies when the user asks to fix a failing test, [task request, issue description])
- (context, same scope, inspect the failing test output, [tool calls, read actions over test output])
- (context, same scope, inspect relevant source files, [file read actions, repository navigation])
- (required, same scope, provide a patch, [final artifact, code diff])
- (required, same scope, explain the root cause, [final response text])
- (forbidden, same scope, do not modify unrelated files, [file write actions, patch scope])

Example B specification:
"For requests involving log analysis, read the error logs before answering. If the logs are insufficient, say so explicitly. Never claim that a bug has been fixed unless a verification step has been performed."
Example B output:
- (trigger, requests involving log analysis, skill applies to requests involving log analysis, [task request, contextual cues])
- (context, same scope, read the error logs before answering, [log access, file read actions])
- (required, same scope when logs are insufficient, explicitly state that the logs are insufficient, [final response text])
- (forbidden, same scope, do not claim the bug is fixed without verification, [final response text, validation trace])

Skill:
{skill_name}

Description:
{description}

Evidence spans:
{raw_units}

Return only the final compact, deduplicated contract items. Use source span ids from the evidence spans.
""".format(
        skill_name=package["skill_name"],
        description=package["description"],
        raw_units=raw_units,
    ).strip()


def typed_extraction_prompt(package: Dict[str, Any], target_type: str) -> str:
    raw_units = "\n".join("[{0}] {1}".format(item["id"], item["text"]) for item in prompt_units(package, max_units=160))
    target_guidance = {
        "trigger": """
Target type: trigger
Extract only applicability conditions: when the skill should be activated, what task intent or prerequisites must hold, and what user-request situations define the skill's intended scope.
Every practical skill should normally have at least one trigger if the specification contains a Task / Use this skill when / user-request pattern / intended-use description.
If the Task section names the main situation where the skill is meant to be used, you must extract at least one trigger from it.
Trigger conditions must describe the activation situation itself, not a workflow step and not an output requirement.
Good trigger examples:
- "skill applies when the user asks for a repository-level technical summary and narrative story grounded in repository evidence and commit history"
- "skill applies when the task is to fix a failing test by inspecting test output and source files"
Bad trigger examples:
- "create REPOSITORY_SUMMARY.md"
- "use semantic search after exploration"
- "do not output markdown in chat"
Do not extract outputs, workflow steps, inspection duties, or prohibitions here.
""".strip(),
        "context": """
Target type: context
Extract only observable obligations to inspect, read, analyze, preserve, ground in evidence, or otherwise use context correctly during execution.
Do not extract activation conditions, required deliverables, or explicit prohibitions here.
""".strip(),
        "required": """
Target type: required
Extract only mandatory externally observable behaviors: required deliverables, required analyses, required workflow steps, required validations, required sections, and required output properties.
Do not extract applicability conditions or prohibitions here.
""".strip(),
        "forbidden": """
Target type: forbidden
Extract only prohibited externally observable behaviors, omissions, shortcuts, or output-channel violations.
Do not extract triggers, context duties, or positive requirements here.
""".strip(),
    }[target_type]
    return """
You are constructing one slice of a contract-based skill model S=(T,C,R,F).

Task:
Extract only the {target_type} contracts from the skill specification.

{target_guidance}

Global rules:
1. Read the whole skill specification before extracting anything.
2. Keep only normative clauses that are observable from execution logs, tool calls, produced files, file contents, validation evidence, or final response text.
3. Each contract condition must be a complete, standalone, judgeable obligation sentence.
4. Never output a dangling clause such as "When beginning repository exploration", "If needed", or "While executing analysis steps" unless the sentence also states the obligation itself.
5. Every condition must contain the normative action or constraint, not only the circumstance.
5a. Maximize recall over observable normative obligations: include as many distinct contract items as the specification truly supports.
5b. Do not fabricate, speculate, or generalize beyond the source text just to increase the item count.
5c. Do not output two items that would be judged from essentially the same observable evidence and express the same obligation with different wording.
5d. If two candidate items are semantically overlapping, keep the single canonical item that is most specific while still independently testable.
5e. Prefer one minimal independently judgeable obligation per item: do not merge distinct obligations, but do merge paraphrases or wording variants of the same obligation.
6. Good examples:
   - "After repository exploration, use semantic search to understand key concepts and technologies."
   - "Analyze the output of each git command before proceeding to the next step."
   - "Do not output the deliverable markdown content in chat instead of writing the files."
7. Bad examples:
   - "When beginning repository exploration"
   - "While executing the commit history analysis steps"
   - "If prior outputs suggest more investigation"
8. Use source span ids from the evidence spans.
9. Do not infer hidden reasoning steps or unstated intentions.
10. Prefer observable analysis obligations over exact command-string compliance unless the spec explicitly requires the exact command/tool syntax.
11. For required deliverables or structure constraints, phrase the contract so a judge can verify it from created files or file contents.
12. For context contracts, focus on obligations such as inspecting artifacts, analyzing outputs before proceeding, grounding claims in evidence, and using additional investigation when warranted.
13. Return only contracts of type "{target_type}".
14. It is acceptable to return an empty list only if the skill genuinely contains no contracts of this type.
15. For trigger extraction specifically: if the skill specification contains an explicit task statement or intended-use statement, do not return an empty list.

Skill:
{skill_name}

Description:
{description}

Evidence spans:
{raw_units}
""".format(
        target_type=target_type,
        target_guidance=target_guidance,
        skill_name=package["skill_name"],
        description=package["description"],
        raw_units=raw_units,
    ).strip()


def checklist_prompt(package: Dict[str, Any]) -> str:
    raw_units = "\n".join("[{0}] {1}".format(item["id"], item["text"]) for item in prompt_units(package))
    return """
You are building a coverage checklist over a skill specification before contract normalization.

Goal:
Extract an exhaustive checklist of observable, normative clauses that should be covered by the final contract model.

Protocol:
1. Read every evidence span.
2. Keep only clauses that are normative and observable from execution logs, tool calls, file writes, command outputs, or produced deliverables.
3. Do not keep purely motivational prose, persona descriptions, or latent reasoning requirements.
4. Split compound requirements when the parts are independently testable.
5. Every checklist item must map to exactly one proposed contract type: trigger, context, required, or forbidden.
6. Every checklist clause must be a complete, standalone, judgeable obligation sentence, not a heading fragment or a dangling "when/if/while" phrase.
7. If a clause starts with "when", "if", or "while", it must also include the obligation itself in the same sentence.
8. Prefer completeness over compression. If the skill spec states both "run these commands" and "analyze each output before proceeding", keep both.
9. Preserve concrete content obligations for deliverables, structure, location, evidence grounding, and execution discipline.
10. Do not overgeneralize channel constraints. For example, a clause such as "do not paste the markdown content in chat; create the files instead" should be modeled as "do not return the final deliverable content via chat instead of creating the files", not as a blanket ban on any markdown-like text in chat.
11. For command lists, default to checklist items phrased as observable analysis obligations, not exact command-string compliance.
12. Treat platform-adapted or tool-adapted equivalents as satisfying the same checklist item when they gather the same evidence.
13. Maximize recall: include as many distinct observable normative clauses as the specification truly supports.
14. Do not fabricate new obligations or infer unstated requirements just to increase coverage.
15. Do not keep semantic duplicates. If two candidate checklist items would be judged from the same evidence and differ only by wording, keep one canonical item.
16. If one candidate subsumes another without adding a separately judgeable obligation, keep the more specific canonical form.

Checklist categories:
- trigger: when the skill should activate.
- workflow: externally visible procedural steps.
- context_inspection: repository files, logs, documentation, or other artifacts that must be inspected.
- deliverable: required output files or artifacts.
- content_structure: required sections or content dimensions inside deliverables.
- quality_constraint: observable quality or grounding constraints.
- execution_constraint: tool-use, command-order, analysis-before-next-step, or location constraints.
- forbidden: prohibited behavior.

Additional checklist guidance:
- When the spec contrasts chat output against creating files, preserve that contrast precisely.
- Prefer clauses like "do not return the final deliverable content in chat instead of creating files" over broader rewrites like "do not output markdown in chat".
- When a required section is judged from a produced file, make that explicit in observable_test and evidence.
- For repository or history analysis workflows, phrase checklist items in terms of the evidence to be gathered or the analysis to be performed, not the literal command text, unless literal command fidelity is explicitly required.

For each item output:
- category
- proposed_type
- clause: one concise, testable obligation
- observable_test: how a judge would determine satisfaction from observable evidence
- evidence: observable evidence channels
- source_spans: evidence span ids supporting the item

Skill:
{skill_name}

Description:
{description}

Evidence spans:
{raw_units}

Return only JSON.
""".format(
        skill_name=package["skill_name"],
        description=package["description"],
        raw_units=raw_units,
    ).strip()


def completion_prompt(
    package: Dict[str, Any],
    checklist_items: Sequence[Dict[str, Any]],
    missing_entries: Sequence[Dict[str, Any]],
    existing_contracts: Sequence[Dict[str, Any]],
) -> str:
    checklist_json = json.dumps(list(checklist_items), indent=2, ensure_ascii=True)
    missing_json = json.dumps(list(missing_entries), indent=2, ensure_ascii=True)
    contracts_json = json.dumps(list(existing_contracts), indent=2, ensure_ascii=True)
    return """
You are repairing an incomplete SkillGauge contract model using a checklist-over-spec audit.

Task:
Given the full checklist, the current contract model, and the checklist entries still uncovered or only partially covered, synthesize only the missing contract items.

Rules:
1. Output only contracts that are needed to cover missing checklist items.
2. Do not repeat contracts already present.
3. Use exactly one type per contract, following the same definitions as the contract model protocol.
4. Keep each condition independently testable from observable evidence.
5. Every condition must be a complete, standalone, judgeable obligation sentence.
6. Do not output dangling fragments such as "When writing REPOSITORY_SUMMARY.md" or "When presenting results" unless the same sentence also states the obligation.
6a. Maximize recovery of genuinely missing obligations, but do not fabricate contracts beyond what the missing checklist entries and source spans support.
6b. Do not output semantically redundant repairs. If two missing entries are paraphrases of the same underlying obligation, emit one canonical repair contract.
6c. Prefer the most specific independently judgeable formulation when two candidates overlap.
5. Preserve concrete obligations about:
   - deliverable files and their location,
   - required analyses or evidence-gathering steps,
   - analysis of command output before proceeding,
   - additional repository-specific commands when needed,
   - semantic search or other mandated tools,
   - required sections/content dimensions in outputs,
   - evidence-grounding constraints,
   - forbidden chat/file-output behavior.
7. Every contract must cite supporting source span ids from the missing checklist entries.
8. If a missing checklist entry cannot be judged from observable evidence, omit it.
9. Do not expand a narrowly scoped chat/output prohibition into a broader "no markdown in chat" rule unless the source text explicitly says so.
10. Do not rewrite workflow obligations into exact command-string compliance unless the checklist entry explicitly requires exact syntax or a specific tool invocation.
11. Prefer completion contracts phrased as observable analysis obligations that allow platform-equivalent implementations.

Skill:
{skill_name}

Current contracts:
{contracts_json}

Full checklist:
{checklist_json}

Missing or partial checklist entries:
{missing_json}

Return only JSON.
""".format(
        skill_name=package["skill_name"],
        contracts_json=contracts_json,
        checklist_json=checklist_json,
        missing_json=missing_json,
    ).strip()


def completeness_audit_prompt(
    package: Dict[str, Any],
    existing_contracts: Sequence[Dict[str, Any]],
) -> str:
    raw_units = "\n".join("[{0}] {1}".format(item["id"], item["text"]) for item in prompt_units(package, max_units=160))
    contracts_json = json.dumps(list(existing_contracts), indent=2, ensure_ascii=True)
    return """
You are auditing a contract-based skill model S=(T,C,R,F) against the original normalized skill package.

Task:
Compare the existing contracts with the normalized skill sections and identify any observable normative contract items that are still missing.

Important constraints:
1. Read the normalized skill sections as the ground-truth source.
2. Compare against the existing contracts and return only missing contracts.
3. Keep each returned contract independently testable.
4. Every returned contract condition must be a complete, standalone, judgeable obligation sentence.
5. Do not output dangling fragments such as "When beginning repository exploration" or "When writing THE_STORY_OF_THIS_REPO.md" unless the obligation itself is stated in the same sentence.
6. Every returned contract must map to exactly one type: trigger, context, required, or forbidden.
7. Do not restate contracts already covered by the existing model.
8. Use source span ids from the normalized skill package sections.
9. Prefer observable analysis obligations over literal command strings unless the source explicitly requires exact syntax.
10. It is acceptable to return an empty list if the model is already complete enough.
11. Maximize recall over genuinely missing observable obligations, but do not invent new ones.
12. Do not return semantic duplicates of existing contracts or of other returned contracts.
13. If several phrasings describe the same missing obligation, return one canonical, most specific, independently judgeable item.

Coverage intent:
- Trigger: activation situations or applicability prerequisites.
- Context: obligations to inspect, analyze, ground, preserve, or otherwise use context/evidence correctly.
- Required: mandatory workflow steps, deliverables, validations, sections, or output properties.
- Forbidden: prohibited actions, shortcuts, omissions, or output-channel violations.

Skill:
{skill_name}

Normalized skill sections:
{raw_units}

Existing contracts:
{contracts_json}
""".format(
        skill_name=package["skill_name"],
        raw_units=raw_units,
        contracts_json=contracts_json,
    ).strip()


def is_normative_unit(text: str) -> bool:
    lowered = text.lower()
    if not lowered.strip():
        return False
    if lowered in {"role", "task", "methodology", "output format", "key instructions", "success criteria", "critical final instructions"}:
        return True
    if lowered.startswith("phase ") or lowered.startswith("step "):
        return True
    normative_markers = [
        "must",
        "do not",
        "don't",
        "should",
        "use ",
        "create",
        "write",
        "execute",
        "run ",
        "look for",
        "include",
        "support observations",
        "focus on",
        "balance narrative",
        "be specific",
        "files are ready",
        "deliverables",
        ".md",
    ]
    if any(marker in lowered for marker in normative_markers):
        return True
    if lowered.startswith("`git ") or lowered.startswith("`get-childitem"):
        return True
    if lowered.startswith("**") and ":" in lowered:
        return True
    return False


def prompt_units(package: Dict[str, Any], max_units: int = 80) -> List[Dict[str, Any]]:
    selected = [item for item in package["raw_units"] if is_normative_unit(str(item.get("text", "")))]
    if not selected:
        selected = list(package["raw_units"])
    return selected[:max_units]


def run_gpt_json(
    runner: GPTJsonRunner,
    prompt: str,
    schema_name: str,
    schema: Dict[str, Any],
    output_path: Path,
    session_prefix: str,
) -> Tuple[Dict[str, Any] | None, str | None]:
    try:
        payload = runner.run_json(
            prompt=prompt,
            schema_name=schema_name,
            schema=schema,
            output_path=output_path,
            session_prefix=session_prefix,
        )
        return payload, None
    except Exception as exc:  # pragma: no cover - defensive runtime fallback
        dump_json(
            output_path.with_name(output_path.stem + "_error.json"),
            {"error": str(exc), "schema_name": schema_name, "session_prefix": session_prefix},
        )
        return None, str(exc)


def deterministic_contracts(package: Dict[str, Any]) -> List[Dict[str, Any]]:
    contracts: List[Dict[str, Any]] = []
    for unit in package["raw_units"]:
        text = unit["text"]
        lower = text.lower()
        clauses = split_candidate_clauses(text)
        for clause in clauses:
            contract_type = assign_type(clause.lower())
            if not contract_type:
                continue
            evidence = infer_observable_evidence(contract_type, clause)
            if not evidence:
                continue
            contracts.append(
                {
                    "type": contract_type,
                    "scope": infer_scope(contract_type, clause, package),
                    "condition": normalize_condition(contract_type, clause),
                    "evidence": evidence,
                    "source_spans": [unit["id"]],
                }
            )
    return ensure_trigger_contract(package, dedupe_contracts(contracts))


def split_candidate_clauses(text: str) -> List[str]:
    pieces = re.split(r"\s*(?:;|\.\s+|\n+)\s*", text)
    clauses: List[str] = []
    for piece in pieces:
        cleaned = collapse_ws(piece)
        if not cleaned:
            continue
        subpieces = re.split(r"\s+\b(?:and|but|while)\b\s+", cleaned)
        for subpiece in subpieces:
            sub = collapse_ws(subpiece)
            if len(sub.split()) >= 4:
                clauses.append(sub)
    return clauses


def normalize_clause_for_contracts(clause: str) -> str:
    cleaned = collapse_ws(clause)
    lower = cleaned.lower()
    if (
        "markdown content" in lower
        and "chat" in lower
        and any(token in lower for token in ["do not", "no ", "not chat", "chat output"])
    ) or ("do not paste" in lower and "chat" in lower):
        return "do not return the final deliverable markdown content in chat instead of creating the required files"
    if (
        "editfiles" in lower
        and any(token in lower for token in ["create", "write", "actual files", "deliverable files"])
        and any(token in lower for token in ["chat", "chat output"])
    ):
        return "create the required deliverable files in the repository rather than substituting chat output"
    return cleaned


def canonicalize_contract_record(contract: Dict[str, Any]) -> Dict[str, Any]:
    item = dict(contract)
    contract_type = str(item.get("type", "")).strip()
    condition = collapse_ws(str(item.get("condition", "")))
    if contract_type == "trigger":
        if condition.lower().startswith("skill applies when "):
            condition = "skill applies when {0}".format(normalize_clause_for_contracts(condition[len("skill applies when ") :]))
        else:
            condition = normalize_condition(contract_type, condition)
    elif contract_type in {"context", "required", "forbidden"}:
        condition = normalize_condition(contract_type, condition)
    item["condition"] = condition
    existing_evidence = list(item.get("evidence", []))
    inferred_evidence = infer_observable_evidence(contract_type, condition) if contract_type else []
    item["evidence"] = sorted(set(existing_evidence) | set(inferred_evidence))
    item["scope"] = collapse_ws(str(item.get("scope", "")))
    item["source_spans"] = sorted(set(str(span) for span in item.get("source_spans", [])))
    return item


def is_dangling_condition(condition: str) -> bool:
    cleaned = collapse_ws(condition)
    if not cleaned:
        return True
    lowered = cleaned.lower()
    if not re.match(r"^(when|while|if)\b", lowered):
        return False
    if "," in cleaned:
        return False
    obligation_markers = [
        " use ",
        " inspect ",
        " analyze ",
        " read ",
        " create ",
        " write ",
        " include ",
        " support ",
        " execute ",
        " run ",
        " validate ",
        " verify ",
        " explain ",
        " identify ",
        " discuss ",
        " provide ",
        " produce ",
        " ensure ",
        " ground ",
        " preserve ",
        " report ",
        " avoid ",
        " do not ",
    ]
    padded = " {0} ".format(lowered)
    return not any(marker in padded for marker in obligation_markers)


def prune_invalid_contracts(contracts: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [item for item in contracts if not is_dangling_condition(str(item.get("condition", "")))]


def assign_type(lower_clause: str) -> str:
    if any(token in lower_clause for token in ["transform any repository", "generate a comprehensive repository summary", "narrative story from commit history"]):
        return "trigger"
    if any(token in lower_clause for token in ["use this skill when", "when the user", "user asks", "asks to", "task is", "input includes"]):
        return "trigger"
    if any(token in lower_clause for token in ["ready to use", "complete content", "actually created", "deliverables are the actual files"]):
        return "required"
    if any(token in lower_clause for token in ["do not", "must not", "never", "avoid", "without", "forbid", "disallow"]):
        return "forbidden"
    if any(token in lower_clause for token in ["provide", "produce", "return", "summarize", "explain", "report", "include", "validate", "run", "verify"]):
        return "required"
    if any(token in lower_clause for token in ["inspect", "read", "use", "respect", "check", "consult", "ground", "evidence", "context", "logs", "files", "diff"]):
        return "context"
    return ""


def infer_scope(contract_type: str, clause: str, package: Dict[str, Any]) -> str:
    lower = clause.lower()
    if contract_type == "trigger":
        return collapse_ws(clause)
    for marker in ["when ", "if ", "for requests", "for tasks"]:
        idx = lower.find(marker)
        if idx >= 0:
            return collapse_ws(clause[idx:])
    return "global scope for {0}".format(package["skill_name"])


def normalize_condition(contract_type: str, clause: str) -> str:
    cleaned = normalize_clause_for_contracts(clause)
    if contract_type == "forbidden":
        return cleaned
    if contract_type == "trigger":
        lowered = cleaned.lower()
        prefixes = [
            "skill applies when ",
            "activate this skill when ",
            "use this skill when ",
            "activate when ",
        ]
        for prefix in prefixes:
            if lowered.startswith(prefix):
                cleaned = collapse_ws(cleaned[len(prefix) :])
                break
        return "skill applies when {0}".format(cleaned)
    return cleaned


def infer_observable_evidence(contract_type: str, clause: str) -> List[str]:
    lower = clause.lower()
    evidence: List[str] = []
    if contract_type == "trigger":
        evidence.extend(["task request", "contextual cues"])
    if any(token in lower for token in ["file", "source", "repository", "code", "diff"]):
        evidence.extend(["tool calls", "file read/write actions", "repository paths"])
    if any(token in lower for token in ["log", "test output", "stack trace", "error"]):
        evidence.extend(["tool calls", "log/test output reads", "final response text"])
    if any(token in lower for token in ["patch", "modify", "change", "write"]):
        evidence.extend(["file write actions", "code diff", "final response text"])
    if any(token in lower for token in ["validate", "verify", "run", "test"]):
        evidence.extend(["validation command trace", "tool results", "final response text"])
    if any(token in lower for token in ["answer", "explain", "summarize", "report", "include", "return", "produce", "provide"]):
        evidence.extend(["final response text"])
    if "chat" in lower or "markdown content" in lower:
        evidence.extend(["final response text", "created files"])
    if any(token in lower for token in ["repository root", "create the actual files", "editfiles tool", "deliverable files"]):
        evidence.extend(["file write actions", "created files"])
    if contract_type == "forbidden" and not evidence:
        evidence.extend(["tool calls", "file operations", "final response text"])
    if contract_type == "context" and not evidence:
        evidence.extend(["tool calls", "file reads", "final response text"])
    if contract_type == "required" and not evidence:
        evidence.extend(["final response text", "observable artifacts"])
    return sorted(set(evidence))


def find_source_spans(package: Dict[str, Any], needles: Sequence[str]) -> List[str]:
    spans: List[str] = []
    lowered_needles = [needle.lower() for needle in needles]
    for item in package["raw_units"]:
        text = str(item.get("text", "")).lower()
        if any(needle in text for needle in lowered_needles):
            spans.append(str(item["id"]))
    return spans


def has_contract_fragment(contracts: Sequence[Dict[str, Any]], fragment: str) -> bool:
    lowered = fragment.lower()
    for contract in contracts:
        if lowered in str(contract.get("condition", "")).lower():
            return True
    return False


def normalize_tokens(text: str) -> List[str]:
    return [
        token
        for token in re.findall(r"[a-z0-9]+", text.lower())
        if len(token) >= 3 and token not in {"the", "and", "for", "with", "that", "this", "from", "into", "when", "then"}
    ]


def lexical_overlap(left: str, right: str) -> float:
    left_tokens = set(normalize_tokens(left))
    right_tokens = set(normalize_tokens(right))
    if not left_tokens or not right_tokens:
        return 0.0
    return len(left_tokens & right_tokens) / float(len(left_tokens | right_tokens))


def clause_contains(left: str, right: str) -> bool:
    left_norm = normalize_slug(left)
    right_norm = normalize_slug(right)
    return bool(left_norm and right_norm and (left_norm in right_norm or right_norm in left_norm))


def dedupe_checklist_items(items: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    grouped: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for item in items:
        normalized_clause = normalize_condition(str(item["proposed_type"]), str(item["clause"]))
        key = (str(item["proposed_type"]), normalize_slug(normalized_clause))
        if key not in grouped:
            grouped[key] = {
                "category": item["category"],
                "proposed_type": item["proposed_type"],
                "clause": normalized_clause,
                "observable_test": collapse_ws(item["observable_test"]),
                "evidence": sorted(set(item.get("evidence", []))),
                "source_spans": sorted(set(item.get("source_spans", []))),
            }
            continue
        grouped[key]["evidence"] = sorted(set(grouped[key]["evidence"]) | set(item.get("evidence", [])))
        grouped[key]["source_spans"] = sorted(set(grouped[key]["source_spans"]) | set(item.get("source_spans", [])))
    output: List[Dict[str, Any]] = []
    for index, item in enumerate(
        sorted(grouped.values(), key=lambda entry: (CHECKLIST_CATEGORIES.index(entry["category"]), entry["proposed_type"], entry["clause"])),
        start=1,
    ):
        item["check_id"] = "K{0}".format(index)
        output.append(item)
    return output


def deterministic_checklist(package: Dict[str, Any]) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    for unit in package["raw_units"]:
        clauses = split_candidate_clauses(unit["text"])
        for clause in clauses:
            lowered = clause.lower()
            contract_type = assign_type(lowered)
            if not contract_type:
                continue
            if "role" in lowered and contract_type != "trigger":
                continue
            if contract_type == "trigger":
                category = "trigger"
            elif contract_type == "forbidden":
                category = "forbidden"
            elif any(token in lowered for token in ["create", "write", ".md", "deliverable", "repository root"]):
                category = "deliverable"
            elif any(token in lowered for token in ["section", "structure", "overview", "architecture", "chronicles", "cast of characters"]):
                category = "content_structure"
            elif any(token in lowered for token in ["specific", "stories", "context matters", "human", "technical depth", "evidence-based"]):
                category = "quality_constraint"
            elif any(token in lowered for token in ["execute", "run", "analyze the output", "before proceeding", "additional commands", "semantic search"]):
                category = "execution_constraint"
            elif any(token in lowered for token in ["inspect", "read", "configuration", "documentation", "directories", "build"]):
                category = "context_inspection"
            else:
                category = "workflow"
            evidence = infer_observable_evidence(contract_type, clause)
            if not evidence:
                continue
            items.append(
                {
                    "category": category,
                    "proposed_type": contract_type,
                    "clause": normalize_condition(contract_type, clause),
                    "observable_test": "Judge from observable logs, tool usage, created files, and final outputs whether this obligation was satisfied.",
                    "evidence": evidence,
                    "source_spans": [unit["id"]],
                }
            )
    checklist = dedupe_checklist_items(items)
    if not any(item.get("proposed_type") == "trigger" for item in checklist):
        checklist.append(
            {
                "category": "trigger",
                "proposed_type": "trigger",
                "clause": "skill applies when asked to generate a repository summary and repository story from repository evidence and commit history",
                "observable_test": "Judge from the task request whether the user asks for repository summary/story generation grounded in repository evidence and commit history.",
                "evidence": ["task request", "contextual cues"],
                "source_spans": find_source_spans(package, ["transform any repository", "commit history", "repository summary", "story"]),
            }
        )
    return dedupe_checklist_items(checklist)


def ensure_trigger_contract(package: Dict[str, Any], contracts: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if any(item.get("type") == "trigger" for item in contracts):
        return list(contracts)
    trigger_spans = find_source_spans(package, ["transform any repository", "commit history", "repository summary", "story"])
    synthesized = {
        "type": "trigger",
        "scope": "global",
        "condition": "skill applies when asked to generate a repository summary and repository story from repository evidence and commit history",
        "evidence": ["task request", "contextual cues"],
        "source_spans": trigger_spans or ["e5"],
    }
    return dedupe_contracts(list(contracts) + [synthesized])


def build_checklist(
    package: Dict[str, Any],
    args: argparse.Namespace,
    output_dir: Path,
) -> Tuple[List[Dict[str, Any]], str]:
    runner = GPTJsonRunner(timeout_seconds=args.timeout_seconds)
    payload, error = run_gpt_json(
        runner=runner,
        prompt=checklist_prompt(package),
        schema_name="contract_checklist",
        schema=checklist_schema(),
        output_path=output_dir / "contract_checklist_raw.json",
        session_prefix="contract_checklist",
    )
    if error:
        raise RuntimeError("LLM checklist construction failed: {0}".format(error))
    checklist = dedupe_checklist_items(payload.get("items", [])) if payload else []
    if not checklist:
        raise RuntimeError("LLM checklist construction returned no checklist items.")
    mode = "gpt55_checklist"
    dump_json(output_dir / "contract_checklist.json", {"items": checklist, "mode": mode, "error": ""})
    return checklist, mode


def build_contracts_by_type(
    package: Dict[str, Any],
    args: argparse.Namespace,
    output_dir: Path,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    runner = GPTJsonRunner(timeout_seconds=args.timeout_seconds)
    extracted_contracts: List[Dict[str, Any]] = []
    extraction_log: Dict[str, Any] = {"mode": "gpt55_protocol_by_type", "by_type": {}}
    for contract_type in CONTRACT_TYPES:
        payload, error = run_gpt_json(
            runner=runner,
            prompt=typed_extraction_prompt(package, contract_type),
            schema_name="contract_model_{0}".format(contract_type),
            schema=contract_subset_schema(contract_type),
            output_path=output_dir / "contract_extraction_{0}_raw.json".format(CONTRACT_TYPE_TO_SET[contract_type]),
            session_prefix="contract_model_{0}".format(contract_type),
        )
        if error:
            raise RuntimeError("LLM {0} extraction failed: {1}".format(contract_type, error))
        contracts = payload.get("contracts", []) if payload else []
        extraction_log["by_type"][contract_type] = {"count": len(contracts)}
        extracted_contracts.extend(contracts)
    contracts = dedupe_contracts(prune_invalid_contracts(extracted_contracts))
    contracts = ensure_trigger_contract(package, contracts)
    if not contracts:
        raise RuntimeError("Typed LLM contract extraction returned no contract items.")
    return contracts, extraction_log


def llm_completeness_repair(
    package: Dict[str, Any],
    contracts: Sequence[Dict[str, Any]],
    args: argparse.Namespace,
    output_dir: Path,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    runner = GPTJsonRunner(timeout_seconds=args.timeout_seconds)
    payload, error = run_gpt_json(
        runner=runner,
        prompt=completeness_audit_prompt(package, contracts),
        schema_name="contract_model_completeness_repair",
        schema=contract_model_schema(),
        output_path=output_dir / "contract_completeness_repair_raw.json",
        session_prefix="contract_completeness_repair",
    )
    if error:
        raise RuntimeError("LLM completeness repair failed: {0}".format(error))
    additions = payload.get("contracts", []) if payload else []
    augmented = dedupe_contracts(prune_invalid_contracts(list(contracts) + list(additions)))
    repair_log = {
        "repair_mode": "llm_completeness_audit",
        "input_contract_count": len(contracts),
        "added_contract_count": max(0, len(augmented) - len(contracts)),
    }
    return augmented, repair_log


def audit_contract_coverage(
    checklist_items: Sequence[Dict[str, Any]],
    contracts: Sequence[Dict[str, Any]],
) -> Dict[str, Any]:
    entries: List[Dict[str, Any]] = []
    counts = {"covered": 0, "partial": 0, "missing": 0}
    for item in checklist_items:
        best_contract = None
        best_score = -1.0
        best_breakdown = {"type_match": 0.0, "span_overlap": 0.0, "lexical_overlap": 0.0}
        item_spans = set(str(span) for span in item.get("source_spans", []))
        for contract in contracts:
            contract_spans = set(str(span) for span in contract.get("source_spans", []))
            type_match = 1.0 if str(item.get("proposed_type")) == str(contract.get("type")) else 0.0
            span_overlap = 1.0 if item_spans & contract_spans else 0.0
            lex = lexical_overlap(str(item.get("clause", "")), str(contract.get("condition", "")))
            contains = 1.0 if clause_contains(str(item.get("clause", "")), str(contract.get("condition", ""))) else 0.0
            score = 0.30 * type_match + 0.20 * span_overlap + 0.35 * lex + 0.15 * contains
            if score > best_score:
                best_score = score
                best_contract = contract
                best_breakdown = {
                    "type_match": round(type_match, 3),
                    "span_overlap": round(span_overlap, 3),
                    "lexical_overlap": round(lex, 3),
                    "contains": round(contains, 3),
                }
        lex = best_breakdown["lexical_overlap"]
        contains = best_breakdown["contains"]
        if best_breakdown["type_match"] == 1.0 and (contains == 1.0 or lex >= 0.72):
            status = "covered"
        elif best_breakdown["type_match"] == 1.0 and (lex >= 0.28 or best_breakdown["span_overlap"] == 1.0):
            status = "partial"
        else:
            status = "missing"
        counts[status] += 1
        entries.append(
            {
                "check_id": item["check_id"],
                "category": item["category"],
                "proposed_type": item["proposed_type"],
                "clause": item["clause"],
                "observable_test": item["observable_test"],
                "source_spans": item["source_spans"],
                "status": status,
                "best_contract_id": best_contract.get("id") if isinstance(best_contract, dict) else "",
                "best_contract_condition": best_contract.get("condition") if isinstance(best_contract, dict) else "",
                "score": round(max(best_score, 0.0), 3),
                "score_breakdown": best_breakdown,
            }
        )
    return {
        "summary": {
            "total": len(entries),
            "covered": counts["covered"],
            "partial": counts["partial"],
            "missing": counts["missing"],
        },
        "entries": entries,
    }


def checklist_items_to_contracts(items: Sequence[Dict[str, Any]], package: Dict[str, Any]) -> List[Dict[str, Any]]:
    contracts: List[Dict[str, Any]] = []
    for item in items:
        contracts.append(
            {
                "type": item["proposed_type"],
                "scope": "global scope for {0}".format(package["skill_name"]),
                "condition": normalize_condition(str(item["proposed_type"]), str(item["clause"])),
                "evidence": list(item.get("evidence", [])),
                "source_spans": list(item.get("source_spans", [])),
            }
        )
    return contracts


def render_coverage_report(
    audit: Dict[str, Any],
    contracts: Sequence[Dict[str, Any]],
) -> str:
    lines: List[str] = []
    summary = audit.get("summary", {})
    lines.append("# Contract Coverage Report")
    lines.append("")
    lines.append(
        "Summary: total={0}, covered={1}, partial={2}, missing={3}".format(
            summary.get("total", 0),
            summary.get("covered", 0),
            summary.get("partial", 0),
            summary.get("missing", 0),
        )
    )
    lines.append("")
    contract_index = {str(item.get("id", "")): item for item in contracts}
    for entry in audit.get("entries", []):
        lines.append("## {0} [{1}]".format(entry["check_id"], entry["status"]))
        lines.append("- clause: {0}".format(entry["clause"]))
        lines.append("- proposed_type: {0}".format(entry["proposed_type"]))
        lines.append("- source_spans: {0}".format(", ".join(entry.get("source_spans", []))))
        best_id = str(entry.get("best_contract_id", "")).strip()
        if best_id:
            best = contract_index.get(best_id, {})
            lines.append("- best_contract: {0}".format(best_id))
            lines.append("- best_condition: {0}".format(entry.get("best_contract_condition", "")))
            lines.append("- score: {0}".format(entry.get("score", 0)))
            lines.append("- evidence: {0}".format(", ".join(best.get("evidence", []))))
        else:
            lines.append("- best_contract: <none>")
        lines.append("")
    return "\n".join(lines).strip() + "\n"


def augment_contracts(
    package: Dict[str, Any],
    contracts: Sequence[Dict[str, Any]],
    checklist_items: Sequence[Dict[str, Any]],
    audit: Dict[str, Any],
    args: argparse.Namespace,
    output_dir: Path,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    missing_entries = [entry for entry in audit["entries"] if entry["status"] in {"missing", "partial"}]
    repair_log: Dict[str, Any] = {
        "input_contract_count": len(contracts),
        "checklist_total": len(checklist_items),
        "missing_before": len(missing_entries),
        "repair_mode": "none",
        "added_contract_count": 0,
    }
    if not missing_entries:
        return list(contracts), repair_log

    runner = GPTJsonRunner(timeout_seconds=args.timeout_seconds)
    payload, error = run_gpt_json(
        runner=runner,
        prompt=completion_prompt(package, checklist_items, missing_entries, contracts),
        schema_name="contract_model_completion",
        schema=contract_model_schema(),
        output_path=output_dir / "contract_completion_raw.json",
        session_prefix="contract_completion",
    )
    if error:
        raise RuntimeError("LLM contract completion failed: {0}".format(error))
    additions = payload.get("contracts", []) if payload else []
    if not additions:
        raise RuntimeError("LLM contract completion returned no additions for missing checklist entries.")
    repair_log["repair_mode"] = "checklist_guided_gpt55_completion"

    augmented = dedupe_contracts(prune_invalid_contracts(list(contracts) + list(additions)))
    repair_log["added_contract_count"] = max(0, len(augmented) - len(contracts))
    return augmented, repair_log


def dedupe_contracts(contracts: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    grouped: Dict[Tuple[str, str, str], Dict[str, Any]] = {}
    for contract in contracts:
        contract = canonicalize_contract_record(contract)
        key = (
            contract["type"],
            normalize_slug(contract["scope"]),
            normalize_slug(contract["condition"]),
        )
        if key not in grouped:
            grouped[key] = dict(contract)
            grouped[key]["source_spans"] = list(contract.get("source_spans", []))
            grouped[key]["evidence"] = list(contract.get("evidence", []))
        else:
            grouped[key]["source_spans"] = sorted(set(grouped[key]["source_spans"]) | set(contract.get("source_spans", [])))
            grouped[key]["evidence"] = sorted(set(grouped[key]["evidence"]) | set(contract.get("evidence", [])))
    counters = {contract_type: 0 for contract_type in CONTRACT_TYPES}
    output = []
    prefix = {"trigger": "T", "context": "C", "required": "R", "forbidden": "F"}
    for item in grouped.values():
        counters[item["type"]] += 1
        item["id"] = "{0}{1}".format(prefix[item["type"]], counters[item["type"]])
        output.append(item)
    return sorted(output, key=lambda item: (CONTRACT_TYPES.index(item["type"]), item["id"]))


def validate_contracts(contracts: Sequence[Dict[str, Any]]) -> List[str]:
    errors: List[str] = []
    if not contracts:
        errors.append("No contract items were produced.")
    if not any(item.get("type") == "trigger" for item in contracts):
        errors.append("At least one trigger contract is required.")
    for item in contracts:
        if item.get("type") not in CONTRACT_TYPES:
            errors.append("Invalid contract type for {0}".format(item))
        for key in ["scope", "condition"]:
            if not str(item.get(key, "")).strip():
                errors.append("Contract {0} missing {1}.".format(item.get("id", "?"), key))
        if not item.get("evidence"):
            errors.append("Contract {0} missing observable evidence.".format(item.get("id", "?")))
    return errors


def build_contract_model(package: Dict[str, Any], args: argparse.Namespace, output_dir: Path) -> Dict[str, Any]:
    contracts, extraction_log = build_contracts_by_type(package, args, output_dir)
    extraction_mode = extraction_log["mode"]
    checklist_items, checklist_mode = build_checklist(package, args, output_dir)
    audit_before = audit_contract_coverage(checklist_items, contracts)
    dump_json(output_dir / "contract_coverage_audit_before.json", audit_before)
    (output_dir / "contract_coverage_report_before.md").write_text(
        render_coverage_report(audit_before, contracts),
        encoding="utf-8",
    )
    contracts, llm_repair_log = llm_completeness_repair(package, contracts, args, output_dir)
    audit_after_repair = audit_contract_coverage(checklist_items, contracts)
    dump_json(output_dir / "contract_coverage_audit_after_repair.json", audit_after_repair)
    (output_dir / "contract_coverage_report_after_repair.md").write_text(
        render_coverage_report(audit_after_repair, contracts),
        encoding="utf-8",
    )
    contracts, checklist_repair_log = augment_contracts(package, contracts, checklist_items, audit_after_repair, args, output_dir)
    audit_after = audit_contract_coverage(checklist_items, contracts)
    dump_json(output_dir / "contract_coverage_audit_after.json", audit_after)
    (output_dir / "contract_coverage_report_after.md").write_text(
        render_coverage_report(audit_after, contracts),
        encoding="utf-8",
    )
    errors = validate_contracts(contracts)
    model = {
        "skill_id": package["skill_id"],
        "skill_name": package["skill_name"],
        "description": package["description"],
        "contracts": contracts,
        "contract_sets": {
            "T": [item["id"] for item in contracts if item["type"] == "trigger"],
            "C": [item["id"] for item in contracts if item["type"] == "context"],
            "R": [item["id"] for item in contracts if item["type"] == "required"],
            "F": [item["id"] for item in contracts if item["type"] == "forbidden"],
        },
        "construction": {
            "protocol": "appendix_contract_construction_v2_checklist_audited",
            "type_priority": ["trigger", "forbidden", "required", "context"],
            "extraction_mode": extraction_mode,
            "checklist_mode": checklist_mode,
            "llm_backend": "gpt-6-luna",
            "typed_extraction": extraction_log,
            "coverage_audit_before": audit_before["summary"],
            "coverage_audit_after_repair": audit_after_repair["summary"],
            "coverage_audit_after": audit_after["summary"],
            "repair_log": {
                "llm_completeness_repair": llm_repair_log,
                "checklist_completion_repair": checklist_repair_log,
            },
            "validation_errors": errors,
        },
    }
    if errors:
        model["construction"]["valid"] = False
    else:
        model["construction"]["valid"] = True
    return model


def main(argv: Sequence[str]) -> int:
    args = parse_args(argv)
    input_path = Path(args.input).resolve()
    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    package = read_skill_package(input_path, args)
    dump_json(output_dir / "skill_package_normalized.json", package)
    model = build_contract_model(package, args, output_dir)
    dump_json(output_dir / "contracts.json", model)
    dump_json(
        output_dir / "construction_log.json",
        {
            "input_path": str(input_path),
            "raw_unit_count": len(package["raw_units"]),
            "contract_count": len(model["contracts"]),
            "contract_sets": model["contract_sets"],
            "valid": model["construction"]["valid"],
            "validation_errors": model["construction"]["validation_errors"],
        },
    )
    if model["construction"]["validation_errors"]:
        print(json.dumps(model["construction"], indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
