"""Document-skill subject metadata used by experiment entry points."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List


DOC_SUBJECT_TARGETS: Dict[str, str] = {
    "architecture": "experiments/targets/anthropic_skill_text_workspace",
    "competitive_brief": "experiments/targets/anthropic_skill_text_workspace",
    "dcf_model": "experiments/targets/anthropic_skill_text_workspace",
    "forecast": "experiments/targets/anthropic_skill_text_workspace",
    "incident_response": "experiments/targets/anthropic_skill_text_workspace",
    "research_synthesis": "experiments/targets/anthropic_skill_text_workspace",
    "review_contract": "experiments/targets/anthropic_skill_text_workspace",
    "risk_assessment": "experiments/targets/anthropic_skill_text_workspace",
    "roadmap_update": "experiments/targets/anthropic_skill_text_workspace",
    "synthesize_research": "experiments/targets/anthropic_skill_text_workspace",
    "variance_analysis": "experiments/targets/anthropic_skill_text_workspace",
    "write_spec": "experiments/targets/anthropic_skill_text_workspace",
    "writing_plans": "experiments/targets/anthropic_skill_text_workspace",
}


DEFAULT_DOC_SUBJECTS: List[str] = [
    "architecture",
    "competitive_brief",
    "dcf_model",
    "research_synthesis",
    "risk_assessment",
    "roadmap_update",
    "synthesize_research",
    "writing_plans",
]


EXTRA_DOC_SUBJECTS: List[str] = [
    "incident_response",
    "review_contract",
    "variance_analysis",
    "write_spec",
    "forecast",
]


LEGACY_REVIEWED60_RESULT_ROOTS: Dict[str, Path] = {
    "architecture": Path("experiments/outputs/skillgauge_reviewed60_b1/architecture"),
    "competitive_brief": Path("experiments/outputs/skillgauge_reviewed60_b1/competitive_brief"),
    "dcf_model": Path("experiments/outputs/skillgauge_reviewed60_b1/dcf_model"),
    "research_synthesis": Path("experiments/outputs/skillgauge_reviewed60_b1_remaining/research_synthesis"),
    "risk_assessment": Path("experiments/outputs/skillgauge_reviewed60_b1_remaining/risk_assessment"),
    "roadmap_update": Path("experiments/outputs/skillgauge_reviewed60_b1_remaining/roadmap_update"),
    "synthesize_research": Path("experiments/outputs/skillgauge_reviewed60_b1_remaining/synthesize_research"),
    "writing_plans": Path("experiments/outputs/skillgauge_reviewed60_b1_remaining/writing_plans"),
}
