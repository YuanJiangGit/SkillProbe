"""Software-skill subject metadata used by experiment entry points."""

from __future__ import annotations

from typing import Dict, List


SOFTWARE_SUBJECT_TARGETS: Dict[str, str] = {
    "requesting_code_review": "experiments/targets/requesting_code_review_real_repo",
    "requesting_code_review_realistic": "experiments/targets/requesting_code_review_real_repo",
    "systematic_debugging": "experiments/targets/software_realistic_repo",
    "test_driven_development": "experiments/targets/software_realistic_repo",
    "openclaw_pr_maintainer": "experiments/targets/software_realistic_repo",
    "openclaw_release_maintainer": "experiments/targets/software_realistic_repo",
    "openclaw_secret_scanning_maintainer": "experiments/targets/openclaw_secret_scanning_real_repo",
    "openclaw_ghsa_maintainer": "experiments/targets/software_realistic_repo",
    "openclaw_parallels_smoke": "experiments/targets/software_realistic_repo",
    "backend_patterns": "experiments/targets/software_realistic_repo",
    "wpf_to_winui3_migration": "experiments/targets/software_realistic_repo",
    "add_fallback_commands": "experiments/targets/software_realistic_repo",
    "taskflow": "experiments/targets/software_realistic_repo",
    "session_logs": "experiments/targets/software_realistic_repo",
    "openclaw_test_heap_leaks": "experiments/targets/software_realistic_repo",
    "healthcheck": "experiments/targets/software_realistic_repo",
}


DEFAULT_SOFTWARE_SUBJECTS: List[str] = [
    "requesting_code_review",
    "systematic_debugging",
    "test_driven_development",
    "openclaw_pr_maintainer",
    "openclaw_release_maintainer",
    "openclaw_secret_scanning_maintainer",
    "openclaw_ghsa_maintainer",
    "openclaw_parallels_smoke",
    "backend_patterns",
    "wpf_to_winui3_migration",
    "add_fallback_commands",
    "taskflow",
]
