"""Configuration objects for the SkillCheck entry point."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional


@dataclass
class SkillCheckConfig:
    subjects_dir: Path
    target_repo: Path
    output_dir: Path
    subjects: List[str]
    property_budget: int = 5
    target_property_count: int = 5
    target_property_ids: List[str] = field(default_factory=list)
    runs: int = 1
    random_seed: int = 7
    openclaw_bin: str = "openclaw"
    openclaw_agent: str = "main"
    openclaw_thinking: str = "low"
    openclaw_session_root: Optional[Path] = None
    openclaw_verbose: str = "off"
    openclaw_timeout_seconds: int = 720
    gpt_timeout_seconds: int = 360
    max_drop_ratio: float = 0.4
    min_drop_denominator: int = 4
    max_generation_attempts: int = 40
    skillcheck_ablation: str = "full"
    always_run_property_budget: bool = True
    force: bool = False
    resume_existing: bool = False
    skip_native_skill_preflight: bool = False
    checker_protocol: str = "behavioral-v1"
    host_receipts: Optional[Path] = None
