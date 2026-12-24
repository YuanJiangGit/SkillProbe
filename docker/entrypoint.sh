#!/usr/bin/env bash
set -euo pipefail

WORKSPACE="${SKILLCHECK_HOME:-/workspace}"
OUTPUT_DIR="${SKILLCHECK_OUTPUT_DIR:-/workspace/outputs}"
SUBJECTS_DIR="${SKILLCHECK_SUBJECTS_DIR:-/workspace/experiments/subjects_raw_only_balanced}"
MODEL="${SKILLCHECK_MODEL:-gpt-6-luna}"
PROVIDER="${SKILLCHECK_MODEL_PROVIDER:-docker}"
BASE_URL="${OPENAI_BASE_URL:-${SKILLCHECK_BASE_URL:-https://api.openai.com/v1}}"
API_KEY="${OPENAI_API_KEY:-${SKILLCHECK_API_KEY:-}}"
WIRE_API="${OPENAI_WIRE_API:-responses}"
OPENCLAW_API="${OPENCLAW_EXPERIMENT_API:-}"

if [[ -z "${OPENCLAW_API}" ]]; then
  case "${WIRE_API}" in
    responses)
      OPENCLAW_API="openai-responses"
      ;;
    openai-responses|openai-chatgpt-responses|openai-completions|anthropic-messages|google-generative-ai|google-vertex|github-copilot|bedrock-converse-stream|ollama|azure-openai-responses)
      OPENCLAW_API="${WIRE_API}"
      ;;
    *)
      OPENCLAW_API="openai-completions"
      ;;
  esac
fi

mkdir -p "${HOME}/.codex" "${WORKSPACE}/experiments/.openclaw_state" "${OUTPUT_DIR}"

if [[ -n "${API_KEY}" ]]; then
  cat > "${HOME}/.codex/auth.json" <<JSON
{"OPENAI_API_KEY":"${API_KEY}"}
JSON
fi

cat > "${HOME}/.codex/config.toml" <<TOML
model = "${MODEL}"
model_provider = "${PROVIDER}"

[model_providers.${PROVIDER}]
base_url = "${BASE_URL}"
wire_api = "${WIRE_API}"
TOML

export OPENCLAW_EXPERIMENT_PROVIDER="${OPENCLAW_EXPERIMENT_PROVIDER:-${PROVIDER}}"
export OPENCLAW_EXPERIMENT_MODEL="${OPENCLAW_EXPERIMENT_MODEL:-${MODEL}}"
export OPENCLAW_EXPERIMENT_BASE_URL="${OPENCLAW_EXPERIMENT_BASE_URL:-${BASE_URL}}"
if [[ -n "${API_KEY}" ]]; then
  export OPENCLAW_EXPERIMENT_API_KEY="${OPENCLAW_EXPERIMENT_API_KEY:-${API_KEY}}"
fi
export OPENCLAW_EXPERIMENT_API="${OPENCLAW_API}"
export OPENCLAW_EXPERIMENT_REASONING="${OPENCLAW_EXPERIMENT_REASONING:-true}"
export OPENCLAW_EXPERIMENT_CONTEXT_WINDOW="${OPENCLAW_EXPERIMENT_CONTEXT_WINDOW:-262144}"
export OPENCLAW_EXPERIMENT_MAX_TOKENS="${OPENCLAW_EXPERIMENT_MAX_TOKENS:-32768}"
export OPENCLAW_STATE_DIR="${OPENCLAW_STATE_DIR:-${WORKSPACE}/experiments/.openclaw_state}"
export OPENCLAW_CONFIG_PATH="${OPENCLAW_CONFIG_PATH:-${WORKSPACE}/experiments/.openclaw_state/openclaw.json}"

cmd="${1:-help}"
NEEDS_API=0
case "${cmd}" in
  prepare|skillcheck|skillcheck-software12|openclaw)
    NEEDS_API=1
    ;;
esac

if [[ -z "${API_KEY}" && "${NEEDS_API}" == "1" ]]; then
  echo "ERROR: set OPENAI_API_KEY or SKILLCHECK_API_KEY before running LLM/OpenClaw commands." >&2
  exit 2
fi

if [[ -n "${API_KEY}" ]]; then
  PYTHONPATH="${WORKSPACE}/experiments" python3 - <<'PY'
from pathlib import Path
from common import dump_json, openclaw_default_minimal_config

path = Path("/workspace/experiments/.openclaw_state/openclaw.json")
dump_json(path, openclaw_default_minimal_config())
PY
fi

case "${cmd}" in
  help)
    cat <<'EOF'
SkillCheck Docker image

Commands:
  help                         Show this help.
  bash | shell                  Open an interactive shell.
  prepare [args...]             Run raw-package property/checker preparation.
  audit [args...]               Audit prepared property/checker bundles.
  skillcheck [args...]          Run SkillCheck_entry.py with bundled subjects.
  skillcheck-software12 [args...] Run the bundled 12 software skills in three repo groups.
  openclaw [args...]            Invoke OpenClaw CLI directly.

Required environment for LLM/OpenClaw commands:
  OPENAI_API_KEY=<key>
  OPENAI_BASE_URL=<OpenAI-compatible base URL>     default: https://api.openai.com/v1
  SKILLCHECK_MODEL=<model>                         default: gpt-6-luna

Bundled paths:
  /workspace/experiments/raw_skill_packages
  /workspace/experiments/subjects_raw_only_balanced
  /workspace/experiments/evaluation/property_checkers.py
  /workspace/outputs
EOF
    ;;
  bash|shell)
    exec /bin/bash
    ;;
  prepare)
    shift
    exec python3 "${WORKSPACE}/experiments/skillcheck_prepare/prepare_entry.py" "$@"
    ;;
  audit)
    shift
    exec python3 "${WORKSPACE}/experiments/skillcheck_prepare/audit_prepared.py" "$@"
    ;;
  skillcheck)
    shift
    exec python3 "${WORKSPACE}/SkillCheck_entry.py" \
      --subjects-dir "${SUBJECTS_DIR}" \
      --output-dir "${OUTPUT_DIR}/skillcheck" \
      "$@"
    ;;
  skillcheck-software12)
    shift
    exec "${WORKSPACE}/docker/run_software12.sh" "$@"
    ;;
  openclaw)
    shift
    exec openclaw "$@"
    ;;
  *)
    exec "$@"
    ;;
esac
