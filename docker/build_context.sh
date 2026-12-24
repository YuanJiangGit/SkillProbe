#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CONTEXT="${1:-${ROOT}/.docker_context_skillcheck}"
CONTEXT_NAME="$(basename "${CONTEXT}")"

case "${CONTEXT}" in
  ""|"/"|".")
    echo "Refusing unsafe Docker context path: ${CONTEXT}" >&2
    exit 2
    ;;
esac

rm -rf "${CONTEXT}"
mkdir -p "${CONTEXT}"

rsync -a \
  --exclude ".git" \
  --exclude ".DS_Store" \
  --exclude "${CONTEXT_NAME}" \
  --exclude "docker_outputs" \
  --exclude "SkillProbe.zip" \
  --exclude "experiments/outputs" \
  "${ROOT}/" "${CONTEXT}/"

echo "Prepared Docker context at ${CONTEXT}"
du -sh "${CONTEXT}" 2>/dev/null || true
