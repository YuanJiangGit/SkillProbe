# SkillProbe

This repository provides the open-source implementation and reproducibility package for the paper **SkillProbe: Refutation-Guided Counterexample Generation for Testing LLM Agent Skills**. SkillProbe is a property-based testing framework for exposing behavioral failures in reusable LLM agent skills. It turns user-specified skill requirements into executable properties, performs property-first counterexample search through targeted request mutations, executes each candidate through OpenClaw with the skill loaded natively, and judges the resulting trace with deterministic property checkers.

### Skill Sources

The prepared suite contains 24 skills: 12 software-engineering skills and 12 document-oriented skills. The evaluated skills are primarily drawn from four public repositories: [microsoft/PowerToys](https://github.com/microsoft/PowerToys), [anthropics/knowledge-work-plugins](https://github.com/anthropics/knowledge-work-plugins), [anthropics/financial-services](https://github.com/anthropics/financial-services), and [openclaw/openclaw](https://github.com/openclaw/openclaw). Additional skills from other public sources, including obra, affaan-m, and nousresearch, are also included. Per-skill source information is recorded in the raw skill packages and the suite manifest.

## 🗂️ Directory structure

```text
SkillProbe/
|-- SkillCheck_entry.py                 # main experiment CLI
|-- Dockerfile                          # source-image build
|-- docker/                             # container helpers and API configuration
|-- replication/                        # paper supplement catalogs
`-- experiments/
    |-- skillcheck/                     # counterexample search
    |-- skillcheck_prepare/             # property/checker preparation
    |-- evaluation/                     # deterministic checkers and metrics
    |-- execution/                      # OpenClaw and trace adapters
    |-- generation/                     # mutation and admission helpers
    |-- raw_skill_packages/             # original skill packages
    |-- subjects_raw_only_balanced.zip  # prepared 24-skill suite (unpack for source use)
    `-- targets/                        # target workspaces for native-skill runs
```

## ⚙️ Requirements

- Docker Engine or Docker Desktop using Linux containers;
- a model API key and base URL.

## 🚀 Quick start

### 1. Configure API access

From the repository root:

```bash
cp docker/skillcheck.env.example docker/skillcheck.env
```

PowerShell equivalent:

```powershell
Copy-Item docker/skillcheck.env.example docker/skillcheck.env
```

Edit `docker/skillcheck.env`:

```dotenv
OPENAI_API_KEY=sk-your-key
OPENAI_BASE_URL=https://api.openai.com/v1
SKILLCHECK_MODEL=gpt-6-luna
OPENAI_WIRE_API=responses
```

Use the base URL, model name, and wire API supported by your provider. The default is the Responses API (`responses`).

### 2. Pull the published image

The Linux ARM64 image includes OpenClaw, the prepared suite, and the target workspaces required for end-to-end experiments.

```bash
docker pull --platform linux/arm64 ghcr.io/yuanjianggit/skillprobe:v1.0.1-arm64
docker run --rm ghcr.io/yuanjianggit/skillprobe:v1.0.1-arm64 help
```

### 3. Run one skill

This runs all five prepared properties of `openclaw_release_maintainer` with a budget of one seed plus five generated candidates per property:

```bash
mkdir -p docker_outputs

docker run --rm \
  --env-file docker/skillcheck.env \
  -v "$PWD/docker_outputs:/workspace/outputs" \
  ghcr.io/yuanjianggit/skillprobe:v1.0.1-arm64 skillcheck \
  --subjects openclaw_release_maintainer \
  --target-repo /workspace/experiments/targets/software_realistic_repo \
  --property-budget 5 \
  --target-property-count 5 \
  --runs 1 \
  --random-seed 7 \
  --openclaw-timeout-seconds 1200 \
  --gpt-timeout-seconds 360 \
  --force
```

The maximum is 30 judged executions: `5 × (1 seed + 5 generated)`. Generation limits or execution failures may reduce the final count. For a minimal smoke test, set both `--property-budget` and `--target-property-count` to `1` (one seed plus at most one generated candidate).

Results are written to `docker_outputs/skillcheck/` on the host.

## 🧪 Running experiments

### Run the bundled 12 software skills

```bash
mkdir -p docker_outputs

docker run --rm \
  --env-file docker/skillcheck.env \
  -v "$PWD/docker_outputs:/workspace/outputs" \
  ghcr.io/yuanjianggit/skillprobe:v1.0.1-arm64 skillcheck-software12 \
  --property-budget 5 \
  --target-property-count 5 \
  --runs 1 \
  --random-seed 7 \
  --openclaw-timeout-seconds 1200 \
  --gpt-timeout-seconds 360 \
  --force
```

The wrapper selects the appropriate target workspace for each software skill.

### Experiment controls

Use `--runs N` for repeated runs and `--random-seed N` to set the base random seed. The `--skillcheck-ablation` options are `full` (default), `no_direction`, `no_frontier_parent`, and `no_mrc_feedback`.

For all options:

```bash
docker run --rm --env-file docker/skillcheck.env \
  ghcr.io/yuanjianggit/skillprobe:v1.0.1-arm64 skillcheck --help
```

## 🧩 Prepared properties and checkers

The archive `experiments/subjects_raw_only_balanced.zip` contains the prepared skill packages, contracts, properties, deterministic checker configurations, and one `q`-only seed per property. Each skill has five properties covering required effects, temporal ordering, and safety. The published image already includes the extracted directory. Before running or building from a source checkout, extract the archive:

```bash
unzip -o experiments/subjects_raw_only_balanced.zip -d experiments
```

## 📊 Metrics

The main aggregate metrics are implemented in `experiments/evaluation/property_metrics.py`:

| Metric | Definition |
| --- | --- |
| CER | Failure-revealing judged executions divided by all judged executions. |
| UPV | Number of unique violated target properties divided by the number of selected target properties. |
| Task success rate | LLM-judged substantially completed task responses divided by all judged executions. |
| Time to first counterexample | One-based execution index of the first newly observed property violation or MRC; `0` if none is found. |

## 📦 Container isolation and output persistence

Each `docker run --rm` starts a fresh container; its writable layer and OpenClaw state are removed when it exits. The bind mount `-v "$PWD/docker_outputs:/workspace/outputs"` preserves results on the host. `--force` replaces the configured output tree, including its mounted host files; use a separate host output directory for each experiment you want to retain.

## 🛠️ Building from source

```bash
docker build -t skillcheck:source .
```
