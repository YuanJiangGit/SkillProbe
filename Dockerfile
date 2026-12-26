FROM node:22-bookworm-slim

ARG OPENCLAW_NPM_SPEC=openclaw@2026.7.1

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    SKILLCHECK_HOME=/workspace \
    SKILLCHECK_SUBJECTS_DIR=/workspace/experiments/subjects_raw_only_balanced \
    SKILLCHECK_OUTPUT_DIR=/workspace/outputs

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        bash \
        ca-certificates \
        coreutils \
        curl \
        gh \
        git \
        jq \
        python3 \
        python3-pip \
        ripgrep \
    && rm -rf /var/lib/apt/lists/*

RUN corepack enable \
    && npm install -g "${OPENCLAW_NPM_SPEC}"

WORKDIR /workspace

COPY SkillCheck_entry.py /workspace/SkillCheck_entry.py
COPY experiments /workspace/experiments
COPY docker /workspace/docker

RUN python3 -m zipfile -e experiments/subjects_raw_only_balanced.zip experiments \
    && mkdir -p /workspace/outputs /workspace/experiments/.openclaw_state \
    && chmod +x /workspace/docker/entrypoint.sh /workspace/docker/run_software12.sh

ENTRYPOINT ["/workspace/docker/entrypoint.sh"]
CMD ["help"]
