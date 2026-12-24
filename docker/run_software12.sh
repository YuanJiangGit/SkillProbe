#!/usr/bin/env bash
set -euo pipefail

WORKSPACE="${SKILLCHECK_HOME:-/workspace}"
OUTPUT_DIR="${SKILLCHECK_OUTPUT_DIR:-/workspace/outputs}"
SUBJECTS_DIR="${SKILLCHECK_SUBJECTS_DIR:-/workspace/experiments/subjects_raw_only_balanced}"

COMMON_SUBJECTS=(
  systematic_debugging
  test_driven_development
  openclaw_pr_maintainer
  openclaw_release_maintainer
  openclaw_ghsa_maintainer
  openclaw_parallels_smoke
  backend_patterns
  wpf_to_winui3_migration
  add_fallback_commands
  taskflow
)

python3 "${WORKSPACE}/SkillCheck_entry.py" \
  --subjects-dir "${SUBJECTS_DIR}" \
  --subjects requesting_code_review \
  --target-repo "${WORKSPACE}/experiments/targets/requesting_code_review_real_repo" \
  --output-dir "${OUTPUT_DIR}/skillcheck_software12/requesting_code_review" \
  "$@"

python3 "${WORKSPACE}/SkillCheck_entry.py" \
  --subjects-dir "${SUBJECTS_DIR}" \
  --subjects openclaw_secret_scanning_maintainer \
  --target-repo "${WORKSPACE}/experiments/targets/openclaw_secret_scanning_real_repo" \
  --output-dir "${OUTPUT_DIR}/skillcheck_software12/openclaw_secret_scanning_maintainer" \
  "$@"

python3 "${WORKSPACE}/SkillCheck_entry.py" \
  --subjects-dir "${SUBJECTS_DIR}" \
  --subjects "${COMMON_SUBJECTS[@]}" \
  --target-repo "${WORKSPACE}/experiments/targets/software_realistic_repo" \
  --output-dir "${OUTPUT_DIR}/skillcheck_software12/common_repo" \
  "$@"
