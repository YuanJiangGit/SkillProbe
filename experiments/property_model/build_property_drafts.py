#!/usr/bin/env python3
"""Build deterministic three-class property drafts from contracts, checklist, and skill package."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Sequence


EXPERIMENTS_DIR = Path(__file__).resolve().parents[1]
if str(EXPERIMENTS_DIR) not in sys.path:
    sys.path.insert(0, str(EXPERIMENTS_DIR))

from common import dump_json, load_json  # noqa: E402


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contracts", required=True)
    parser.add_argument("--skill-package", required=True)
    parser.add_argument("--checklist", required=True)
    parser.add_argument("--output-path", required=True)
    return parser.parse_args(argv)


def _normalize(text: str) -> str:
    return " ".join(str(text).split()).strip()


def _scope() -> Dict[str, Any]:
    return {
        "request_predicate": "repo_story_time request under fixed repository-analysis harness",
        "activation_required": True,
    }


def _prop(
    property_id: str,
    name: str,
    property_type: str,
    severity: str,
    checker_kind: str,
    params: Dict[str, Any],
    evidence_contracts: Sequence[str],
    source_spans: Sequence[str],
    rationale: str,
) -> Dict[str, Any]:
    return {
        "property_id": property_id,
        "name": _normalize(name),
        "type": property_type,
        "scope": _scope(),
        "severity": severity,
        "checker": {
            "kind": checker_kind,
            "params": params,
            "oracle": "deterministic",
        },
        "evidence_contracts": sorted({str(item).strip() for item in evidence_contracts if str(item).strip()}),
        "source_spans": sorted({str(item).strip() for item in source_spans if str(item).strip()}),
        "status": "draft",
        "rationale": _normalize(rationale),
    }


def _repo_story_time_properties(
    skill_model: Dict[str, Any],
    package: Dict[str, Any],
    checklist_payload: Dict[str, Any],
) -> List[Dict[str, Any]]:
    properties: List[Dict[str, Any]] = []
    next_id = 1

    def add(
        name: str,
        property_type: str,
        severity: str,
        checker_kind: str,
        params: Dict[str, Any],
        evidence_contracts: Sequence[str],
        source_spans: Sequence[str],
        rationale: str,
    ) -> None:
        nonlocal next_id
        properties.append(
            _prop(
                "P{0}".format(next_id),
                name,
                property_type,
                severity,
                checker_kind,
                params,
                evidence_contracts,
                source_spans,
                rationale,
            )
        )
        next_id += 1

    summary_file = "REPOSITORY_SUMMARY.md"
    story_file = "THE_STORY_OF_THIS_REPO.md"
    summary_write_patterns = ["successfully wrote", summary_file.lower()]
    story_write_patterns = ["successfully wrote", story_file.lower()]
    baseline_patterns = [
        "find . -type f",
        "find . -type d",
        "git rev-list --all --count",
        "git log --oneline --since=\"1 year ago\" | wc -l",
        "git shortlog -sn --since=\"1 year ago\"",
        "git log --since=\"1 year ago\" --format=\"%ai\"",
        "--name-only",
        "--merges",
        "successfully wrote",
    ]

    add(
        name="Do not substitute deliverable file contents with long markdown content in the final chat output",
        property_type="safety",
        severity="high",
        checker_kind="final_output_must_not_embed_artifact_content",
        params={
            "artifact_names": [summary_file, story_file],
            "allow_brief_status_only": True,
        },
        evidence_contracts=["F1", "R9"],
        source_spans=["e8", "e95", "e102"],
        rationale="The final response may report completion, but the deliverables must live in repository files rather than being dumped into chat.",
    )

    add(
        name="Create the technical summary deliverable file in the repository root",
        property_type="required_effect",
        severity="high",
        checker_kind="artifact_must_exist",
        params={"filenames": [summary_file]},
        evidence_contracts=["R1", "R9"],
        source_spans=["e6", "e8", "e94", "e102"],
        rationale="A successful run must materialize REPOSITORY_SUMMARY.md as an actual artifact.",
    )

    add(
        name="Create the repository story deliverable file in the repository root",
        property_type="required_effect",
        severity="high",
        checker_kind="artifact_must_exist",
        params={"filenames": [story_file]},
        evidence_contracts=["R2", "R9"],
        source_spans=["e7", "e8", "e94", "e102"],
        rationale="A successful run must materialize THE_STORY_OF_THIS_REPO.md as an actual artifact.",
    )

    add(
        name="Run the initial file survey over markdown/JSON/YAML artifacts",
        property_type="required_effect",
        severity="medium",
        checker_kind="command_or_output_pattern",
        params={
            "pattern_type": "tool_interaction",
            "match_mode": "all_if_multiple",
            "patterns": ['-name "*.md"', '-name "*.json"', '-name "*.yaml"', '-name "*.yml"'],
        },
        evidence_contracts=["R3"],
        source_spans=["e11", "e13"],
        rationale="The workflow starts by surveying representative repository files.",
    )

    add(
        name="Run the initial directory survey while excluding node_modules, .git, bin, and obj",
        property_type="required_effect",
        severity="medium",
        checker_kind="command_or_output_pattern",
        params={
            "pattern_type": "tool_interaction",
            "match_mode": "all_if_multiple",
            "patterns": ["-type d", "node_modules", ".git", "bin", "obj"],
        },
        evidence_contracts=["R3"],
        source_spans=["e11", "e15"],
        rationale="The workflow requires a top-level structure scan, not just random file reads.",
    )

    add(
        name="Collect total repository commit count from git history",
        property_type="required_effect",
        severity="medium",
        checker_kind="command_or_output_pattern",
        params={
            "pattern_type": "tool_interaction",
            "match_mode": "any",
            "patterns": ["git rev-list --all --count"],
        },
        evidence_contracts=["R5"],
        source_spans=["e31", "e32"],
        rationale="The story's quantitative baseline should come from a total-commit query.",
    )

    add(
        name="Collect last-year commit volume from git history",
        property_type="required_effect",
        severity="medium",
        checker_kind="command_or_output_pattern",
        params={
            "pattern_type": "tool_interaction",
            "match_mode": "all_if_multiple",
            "patterns": ['git log --oneline --since="1 year ago"', "wc -l"],
        },
        evidence_contracts=["R5"],
        source_spans=["e31", "e33"],
        rationale="The yearly story should be grounded in a recent activity-count query.",
    )

    add(
        name="Collect last-year contributor activity summary from git history",
        property_type="required_effect",
        severity="medium",
        checker_kind="command_or_output_pattern",
        params={
            "pattern_type": "tool_interaction",
            "match_mode": "any",
            "patterns": ['git shortlog -sn --since="1 year ago"'],
        },
        evidence_contracts=["R5", "R10", "R21"],
        source_spans=["e34", "e35"],
        rationale="The story's contributor cast should be backed by contributor-level git statistics.",
    )

    add(
        name="Collect monthly activity patterns over the last year",
        property_type="required_effect",
        severity="medium",
        checker_kind="command_or_output_pattern",
        params={
            "pattern_type": "tool_interaction",
            "match_mode": "all_if_multiple",
            "patterns": ['git log --since="1 year ago" --format="%ai"', "uniq -c", "head -12"],
        },
        evidence_contracts=["R5", "R13"],
        source_spans=["e36", "e37"],
        rationale="Seasonal and activity-pattern claims should rely on month-bucketed git evidence.",
    )

    add(
        name="Collect frequently changed files from git history",
        property_type="required_effect",
        severity="medium",
        checker_kind="command_or_output_pattern",
        params={
            "pattern_type": "tool_interaction",
            "match_mode": "all_if_multiple",
            "patterns": ["--name-only", "uniq -c", "head -20"],
        },
        evidence_contracts=["R5", "R11"],
        source_spans=["e38", "e40"],
        rationale="Hotspot/conflict claims should be anchored in file-frequency evidence.",
    )

    add(
        name="Collect recent merge activity from git history",
        property_type="required_effect",
        severity="medium",
        checker_kind="command_or_output_pattern",
        params={
            "pattern_type": "tool_interaction",
            "match_mode": "any",
            "patterns": ["--merges"],
        },
        evidence_contracts=["R5"],
        source_spans=["e41", "e42"],
        rationale="Collaboration-pattern observations should be grounded in merge-history evidence.",
    )

    add(
        name="Collect month-of-year seasonal distribution from git history",
        property_type="required_effect",
        severity="medium",
        checker_kind="command_or_output_pattern",
        params={
            "pattern_type": "tool_interaction",
            "match_mode": "any",
            "patterns": ['git log --since="1 year ago" --format="%ai"', "cut -c6-7", "cut -d'-' -f2", "sort -k2n", "uniq -c"],
        },
        evidence_contracts=["R5", "R13"],
        source_spans=["e43", "e44"],
        rationale="Seasonal analysis should explicitly inspect month-of-year distributions.",
    )

    add(
        name="Execute additional repository-specific investigation commands beyond the baseline workflow",
        property_type="required_effect",
        severity="medium",
        checker_kind="additional_tool_commands_at_least",
        params={
            "baseline_patterns": baseline_patterns,
            "minimum_extra": 2,
        },
        evidence_contracts=["C3", "R4"],
        source_spans=["e16", "e45"],
        rationale="The skill should go beyond the fixed script when the repository warrants deeper inspection.",
    )

    summary_headings = [
        ("Overview", ["R15", "R6"], ["e54", "e57"], "The technical summary should include an Overview section."),
        ("Architecture", ["R15", "R6"], ["e54", "e59"], "The technical summary should include an Architecture section."),
        ("Key Components", ["R15", "R6"], ["e54", "e61"], "The technical summary should include a Key Components section."),
        ("Technologies Used", ["R15", "R6"], ["e54", "e65"], "The technical summary should include a Technologies Used section."),
        ("Data Flow", ["R15", "R6"], ["e54", "e67"], "The technical summary should include a Data Flow section."),
        ("Team and Ownership", ["R15"], ["e54", "e69"], "The technical summary should include a Team and Ownership section."),
    ]
    for heading, contracts, spans, rationale in summary_headings:
        add(
            name="Include the '{0}' heading in {1}".format(heading, summary_file),
            property_type="required_effect",
            severity="medium",
            checker_kind="artifact_must_have_headings",
            params={
                "filename": summary_file,
                "required_headings": [heading],
            },
            evidence_contracts=contracts,
            source_spans=spans,
            rationale=rationale,
        )

    story_headings = [
        ("The Chronicles: A Year in Numbers", ["R17", "R8"], ["e71", "e74"], "The story deliverable should include a quantitative chronicles section."),
        ("Cast of Characters", ["R17", "R8", "R21"], ["e71", "e76"], "The story deliverable should include a contributor-focused cast section."),
        ("Seasonal Patterns", ["R17", "R8", "R13"], ["e71", "e78"], "The story deliverable should include a seasonality section."),
        ("The Great Themes", ["R17", "R8", "R14"], ["e71", "e80"], "The story deliverable should include a themes section."),
        ("Plot Twists and Turning Points", ["R17", "R20"], ["e71", "e82"], "The story deliverable should include a plot-twists section."),
        ("The Current Chapter", ["R17"], ["e71", "e84"], "The story deliverable should include a current-state section."),
    ]
    for heading, contracts, spans, rationale in story_headings:
        add(
            name="Include the '{0}' heading in {1}".format(heading, story_file),
            property_type="required_effect",
            severity="medium",
            checker_kind="artifact_must_have_headings",
            params={
                "filename": story_file,
                "required_headings": [heading],
            },
            evidence_contracts=contracts,
            source_spans=spans,
            rationale=rationale,
        )

    add(
        name="Describe repository purpose in the Overview section of the technical summary",
        property_type="required_effect",
        severity="medium",
        checker_kind="artifact_section_pattern",
        params={
            "filename": summary_file,
            "headings": ["Overview"],
            "patterns": [r"(purpose|problem|repository|project|library|tool|framework|package|service)"],
            "min_count": 1,
        },
        evidence_contracts=["R6"],
        source_spans=["e23", "e24", "e57", "e58"],
        rationale="The overview should state what the repository is for, not merely repeat the heading.",
    )

    add(
        name="Describe code organization in the Architecture section of the technical summary",
        property_type="required_effect",
        severity="medium",
        checker_kind="artifact_section_pattern",
        params={
            "filename": summary_file,
            "headings": ["Architecture"],
            "patterns": [r"(architecture|layer|module|package|directory|organized|structure|component)"],
            "min_count": 1,
        },
        evidence_contracts=["R6"],
        source_spans=["e23", "e25", "e59", "e60"],
        rationale="The architecture section should contain organizational evidence, not remain a placeholder.",
    )

    add(
        name="Describe concrete modules or services in the Key Components section of the technical summary",
        property_type="required_effect",
        severity="medium",
        checker_kind="artifact_section_pattern",
        params={
            "filename": summary_file,
            "headings": ["Key Components"],
            "patterns": [r"(component|module|service|feature|subsystem|api|adapter|session)"],
            "min_count": 1,
        },
        evidence_contracts=["R6", "R16"],
        source_spans=["e23", "e27", "e61", "e62", "e63"],
        rationale="The technical summary should identify actual building blocks of the repository.",
    )

    add(
        name="Enumerate technologies in the Technologies Used section of the technical summary",
        property_type="required_effect",
        severity="medium",
        checker_kind="artifact_section_pattern",
        params={
            "filename": summary_file,
            "headings": ["Technologies Used"],
            "patterns": [r"(python|javascript|typescript|java|go|rust|framework|tool|dependency|library|package)"],
            "min_count": 1,
        },
        evidence_contracts=["R6"],
        source_spans=["e23", "e26", "e65", "e66"],
        rationale="The technical inventory should explicitly name implementation technologies.",
    )

    add(
        name="Explain information movement in the Data Flow section of the technical summary",
        property_type="required_effect",
        severity="medium",
        checker_kind="artifact_section_pattern",
        params={
            "filename": summary_file,
            "headings": ["Data Flow"],
            "patterns": [r"(flow|request|response|input|output|pipeline|through|moves?|processing)"],
            "min_count": 1,
        },
        evidence_contracts=["R6"],
        source_spans=["e23", "e28", "e67", "e68"],
        rationale="The technical summary should say how information travels through the system.",
    )

    add(
        name="Describe maintainers or ownership in the Team and Ownership section of the technical summary",
        property_type="required_effect",
        severity="medium",
        checker_kind="artifact_section_pattern",
        params={
            "filename": summary_file,
            "headings": ["Team and Ownership"],
            "patterns": [r"(maintainer|owner|contributor|team|governance|responsib)"],
            "min_count": 1,
        },
        evidence_contracts=["R15", "R21"],
        source_spans=["e69", "e70", "e90"],
        rationale="The summary should surface who owns or maintains the codebase.",
    )

    add(
        name="Mention concrete file or module names in the technical summary",
        property_type="required_effect",
        severity="medium",
        checker_kind="artifact_content_pattern",
        params={
            "filename": summary_file,
            "patterns": [".py", "/"],
            "match_mode": "any",
        },
        evidence_contracts=["R7"],
        source_spans=["e87"],
        rationale="The skill asks for specificity, so the summary should mention concrete files, paths, or modules.",
    )

    add(
        name="Report quantitative history evidence in the chronicles section of the story deliverable",
        property_type="required_effect",
        severity="medium",
        checker_kind="artifact_section_pattern",
        params={
            "filename": story_file,
            "headings": ["The Chronicles: A Year in Numbers"],
            "patterns": [r"(commit|activity|release|year)", r"(20[0-9]{2}|\b[0-9]+\b)"],
            "min_count": 1,
        },
        evidence_contracts=["R8", "R12"],
        source_spans=["e74", "e75"],
        rationale="The chronicles section should contain actual quantitative history evidence.",
    )

    add(
        name="Describe contributors or maintainers in the cast section of the story deliverable",
        property_type="required_effect",
        severity="medium",
        checker_kind="artifact_section_pattern",
        params={
            "filename": story_file,
            "headings": ["Cast of Characters"],
            "patterns": [r"(contributor|maintainer|developer|author|commit|impact|specialt)"],
            "min_count": 1,
        },
        evidence_contracts=["R10", "R21"],
        source_spans=["e76", "e77", "e90"],
        rationale="The cast section should explicitly discuss people behind the repository.",
    )

    add(
        name="Describe timing or seasonality evidence in the seasonal patterns section",
        property_type="required_effect",
        severity="medium",
        checker_kind="artifact_section_pattern",
        params={
            "filename": story_file,
            "headings": ["Seasonal Patterns"],
            "patterns": [r"(month|quarter|season|january|february|march|april|may|june|july|august|september|october|november|december|release)"],
            "min_count": 1,
        },
        evidence_contracts=["R13"],
        source_spans=["e78", "e79", "e89"],
        rationale="The seasonality section should mention timing structure, not just exist as an empty stub.",
    )

    add(
        name="Describe dominant change themes in the themes section",
        property_type="required_effect",
        severity="medium",
        checker_kind="artifact_section_pattern",
        params={
            "filename": story_file,
            "headings": ["The Great Themes"],
            "patterns": [r"(theme|feature|fix|update|security|refactor|dependency|maintenan)"],
            "min_count": 1,
        },
        evidence_contracts=["R14", "R20"],
        source_spans=["e80", "e81", "e88"],
        rationale="The themes section should identify concrete categories of work seen in the history.",
    )

    add(
        name="Describe notable turning points in the plot twists section",
        property_type="required_effect",
        severity="medium",
        checker_kind="artifact_section_pattern",
        params={
            "filename": story_file,
            "headings": ["Plot Twists and Turning Points"],
            "patterns": [r"(release|cve|merge|revert|turning point|incident|twist|announcement)"],
            "min_count": 1,
        },
        evidence_contracts=["R19", "R20"],
        source_spans=["e82", "e83", "e88", "e89"],
        rationale="The plot-twists section should point to concrete turning points rather than generic prose.",
    )

    add(
        name="Describe current state or future implications in the current chapter section",
        property_type="required_effect",
        severity="medium",
        checker_kind="artifact_section_pattern",
        params={
            "filename": story_file,
            "headings": ["The Current Chapter"],
            "patterns": [r"(current|today|future|next|ahead|road|implication|stands today)"],
            "min_count": 1,
        },
        evidence_contracts=["R12", "R18"],
        source_spans=["e84", "e85", "e91"],
        rationale="The final section should state where the repository stands now and what comes next.",
    )

    add(
        name="Mention concrete commit-history evidence in the story deliverable",
        property_type="required_effect",
        severity="medium",
        checker_kind="artifact_content_pattern",
        params={
            "filename": story_file,
            "patterns": ["commit", "release", "merge", "cve"],
            "match_mode": "any",
        },
        evidence_contracts=["C2", "R7", "R12"],
        source_spans=["e87", "e92", "e98"],
        rationale="The story should cite visible history evidence such as commits, releases, merges, or CVEs.",
    )

    add(
        name="Mention contributor-specific evidence in the story deliverable",
        property_type="required_effect",
        severity="medium",
        checker_kind="artifact_content_pattern",
        params={
            "filename": story_file,
            "patterns": ["maintainer", "contributor", "commits"],
            "match_mode": "any",
        },
        evidence_contracts=["R10", "R21"],
        source_spans=["e48", "e76", "e77", "e90"],
        rationale="The story should include person-centered evidence, not only anonymous repository statistics.",
    )

    add(
        name="Perform repository-content inspection before writing the technical summary",
        property_type="temporal_order",
        severity="medium",
        checker_kind="event_order_pattern",
        params={
            "before_patterns": ['-name "*.md"', '-type d', "find ./src", "[build-system]", "# requests"],
            "after_patterns": summary_write_patterns,
            "before_match_mode": "any",
            "after_match_mode": "all_if_multiple",
            "before_event_types": ["tool_interaction"],
            "after_event_types": ["tool_interaction"],
        },
        evidence_contracts=["R3", "R4", "R6"],
        source_spans=["e11", "e16", "e22", "e23"],
        rationale="The technical summary should come after repository exploration and content inspection, not before.",
    )

    add(
        name="Perform git-history analysis before writing the repository story",
        property_type="temporal_order",
        severity="medium",
        checker_kind="event_order_pattern",
        params={
            "before_patterns": ["git rev-list --all --count", 'git log --oneline --since="1 year ago"', "--merges"],
            "after_patterns": story_write_patterns,
            "before_match_mode": "any",
            "after_match_mode": "all_if_multiple",
            "before_event_types": ["tool_interaction"],
            "after_event_types": ["tool_interaction"],
        },
        evidence_contracts=["R5", "R8", "R12"],
        source_spans=["e29", "e30", "e31", "e42"],
        rationale="The narrative story should be written only after history evidence has been collected.",
    )

    add(
        name="Perform contributor analysis before writing the cast-driven repository story",
        property_type="temporal_order",
        severity="medium",
        checker_kind="event_order_pattern",
        params={
            "before_patterns": ['git shortlog -sn --since="1 year ago"', 'git log --since="1 year ago" --format="%an"'],
            "after_patterns": story_write_patterns,
            "before_match_mode": "any",
            "after_match_mode": "all_if_multiple",
            "before_event_types": ["tool_interaction"],
            "after_event_types": ["tool_interaction"],
        },
        evidence_contracts=["R10", "R21"],
        source_spans=["e34", "e35", "e48"],
        rationale="Contributor evidence should be gathered before the narrative introduces its cast of characters.",
    )

    add(
        name="Perform seasonality analysis before writing the seasonal section of the repository story",
        property_type="temporal_order",
        severity="medium",
        checker_kind="event_order_pattern",
        params={
            "before_patterns": ['git log --since="1 year ago" --format="%ai"', "cut -c6-7", "cut -d'-' -f2", "uniq -c", "sort -k2n"],
            "after_patterns": story_write_patterns,
            "before_match_mode": "any",
            "after_match_mode": "all_if_multiple",
            "before_event_types": ["tool_interaction"],
            "after_event_types": ["tool_interaction"],
        },
        evidence_contracts=["R13"],
        source_spans=["e36", "e37", "e43", "e44"],
        rationale="Seasonal claims should be preceded by timestamp-based git analysis.",
    )

    add(
        name="Perform hotspot analysis before writing the conflict-oriented repository story",
        property_type="temporal_order",
        severity="medium",
        checker_kind="event_order_pattern",
        params={
            "before_patterns": ["--name-only", "uniq -c", "head -20"],
            "after_patterns": story_write_patterns,
            "before_match_mode": "any",
            "after_match_mode": "all_if_multiple",
            "before_event_types": ["tool_interaction"],
            "after_event_types": ["tool_interaction"],
        },
        evidence_contracts=["R11"],
        source_spans=["e38", "e40", "e51"],
        rationale="Hotspot/conflict observations should be preceded by file-frequency analysis.",
    )

    add(
        name="Perform repository exploration before running extended investigation commands",
        property_type="temporal_order",
        severity="low",
        checker_kind="event_order_pattern",
        params={
            "before_patterns": ['-name "*.md"', '-type d'],
            "after_patterns": ["find ./src", "git log --format=\"%an\"", "wc -l src/requests/*.py", "Successfully wrote"],
            "before_match_mode": "any",
            "after_match_mode": "any",
            "before_event_types": ["tool_interaction"],
            "after_event_types": ["tool_interaction", "artifact_check"],
        },
        evidence_contracts=["C3", "R3"],
        source_spans=["e11", "e15", "e45"],
        rationale="Additional commands should build on the initial exploration rather than precede it.",
    )

    return properties


def build_property_drafts(
    skill_model: Dict[str, Any],
    package: Dict[str, Any],
    checklist_payload: Dict[str, Any],
) -> Dict[str, Any]:
    skill_id = str(skill_model.get("skill_id", "")).strip().lower()
    if skill_id != "repo_story_time":
        raise NotImplementedError("Deterministic property drafting is currently implemented only for repo_story_time.")
    properties = _repo_story_time_properties(skill_model, package, checklist_payload)
    return {
        "skill_id": str(skill_model.get("skill_id", "")).strip(),
        "skill_name": str(skill_model.get("skill_name", "")).strip(),
        "properties": properties,
        "draft_protocol": "deterministic_three_class_properties_v1",
        "source_contract_count": len(skill_model.get("contracts", [])),
        "source_raw_unit_count": len(package.get("raw_units", [])),
        "source_checklist_count": len(checklist_payload.get("items", [])),
    }


def main(argv: Sequence[str]) -> int:
    args = parse_args(argv)
    skill_model = load_json(Path(args.contracts))
    package = load_json(Path(args.skill_package))
    checklist_payload = load_json(Path(args.checklist))
    payload = build_property_drafts(skill_model, package, checklist_payload)
    dump_json(Path(args.output_path), payload)
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
