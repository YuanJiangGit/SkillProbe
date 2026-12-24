# SkillProbe

This repository provides the open-source implementation and reproducibility package for the paper **SkillProbe: Refutation-Guided Counterexample Generation for Testing LLM Agent Skills**. SkillProbe is a property-based testing framework for exposing behavioral failures in reusable LLM agent skills. It turns user-specified skill requirements into executable properties, performs property-first counterexample search through targeted request mutations, executes each candidate through OpenClaw with the skill loaded natively, and judges the resulting trace with deterministic property checkers.

This release contains:

- 24 prepared subjects: 12 software-engineering skills and 12 document-oriented skills;
- the corresponding raw skill packages, properties, seed tests, and deterministic checkers;
- the SkillProbe search, execution, and evaluation source code;
- a published container image with OpenClaw and the target workspaces required for end-to-end reproduction.

This README includes:

- Directory structure
- Requirements
- Quick start
- Running experiments
- Prepared properties and checkers
- Outputs and metrics
- Container isolation and output persistence
- Building from source
- Image integrity

---

## 🗂️ Directory structure

```text
SkillProbe/
|-- README.md
|-- LICENSE                            # MIT License
|-- SkillCheck_entry.py                 # main experiment CLI
|-- Dockerfile                          # source-image build
|-- docker-compose.yml                  # source-image helper
|-- .gitignore                          # local secrets, outputs, and image archives
|-- replication/                        # paper supplement catalogs
|-- docker/
|   |-- entrypoint.sh                   # image command dispatcher
|   |-- run_software12.sh               # bundled software-12 wrapper
|   |-- skillcheck.env.example          # API configuration template
|   `-- README.md
`-- experiments/
    |-- skillcheck/                      # counterexample search
    |-- skillcheck_prepare/              # property/checker preparation
    |-- evaluation/                      # deterministic checkers and metrics
    |-- execution/                       # OpenClaw and trace adapters
    |-- generation/                      # mutation and admission helpers
    |-- experiment_suites/               # subject and target mappings
    |-- contract_model/                  # skill-contract normalization
    |-- property_model/                  # property schemas and helpers
    |-- raw_skill_packages/              # original skill packages
    |-- subjects_raw_only_balanced/      # prepared 24-subject suite
    `-- targets/                         # target workspaces for native-skill runs
```

The source archive and source-built image include `experiments/targets/`, which contains the target workspaces required by the native-skill runs. Historical `experiments/outputs/` are omitted.

---

## ⚙️ Requirements

- Docker Engine or Docker Desktop using Linux containers;
- a model API key and base URL.

---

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

Use the exact base URL, model name, and wire API supported by your provider. The packaged default is the Responses API (`responses`).

### 2. Pull the published image

```bash
docker pull --platform linux/arm64 ghcr.io/yuanjianggit/skillprobe:v1.0.1-arm64
```

The published image contains OpenClaw, the prepared suite, and the target workspaces required by the end-to-end experiments.

### 3. Check the image

```bash
docker run --rm ghcr.io/yuanjianggit/skillprobe:v1.0.1-arm64 help
docker run --rm \
  --env-file docker/skillcheck.env \
  ghcr.io/yuanjianggit/skillprobe:v1.0.1-arm64 openclaw --version
```

### 4. Run a minimal smoke test

This evaluates one property with one packaged seed and up to one generated candidate:

```bash
mkdir -p docker_outputs

docker run --rm \
  --env-file docker/skillcheck.env \
  -v "$PWD/docker_outputs:/workspace/outputs" \
  ghcr.io/yuanjianggit/skillprobe:v1.0.1-arm64 skillcheck \
  --subjects openclaw_pr_maintainer \
  --target-repo /workspace/experiments/targets/software_realistic_repo \
  --property-budget 1 \
  --target-property-count 1 \
  --runs 1 \
  --random-seed 7 \
  --openclaw-timeout-seconds 720 \
  --gpt-timeout-seconds 360 \
  --force
```

Results are written to `docker_outputs/skillcheck/` on the host.

---

## 🧪 Running experiments

### Run all five properties of one skill

The following command runs `openclaw_release_maintainer` with the standard five prepared properties:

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

Here, `--property-budget 5` means up to five admitted generated candidates **per property**, in addition to that property's packaged seed. With five selected properties and one run, the maximum is therefore 30 judged executions: `5 x (1 seed + 5 generated)`. Dropped candidates can reduce the final count.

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

The wrapper uses `requesting_code_review_real_repo` for `requesting_code_review` and `software_realistic_repo` for the other software subjects.

### Useful experiment controls

```text
--subjects NAME [NAME ...]            subjects to execute
--target-property-count N             number of properties selected per subject
--target-property-ids P1 [P2 ...]     exact properties to execute
--property-budget N                   admitted generated candidates per property
--runs N                              independent experiment runs
--random-seed N                       base random seed
--openclaw-thinking LEVEL             off|minimal|low|medium|high|xhigh
--skillcheck-ablation MODE            full|no_frontier_parent|no_mrc_feedback
--resume-existing                     reuse a compatible existing output tree
--force                               replace the configured output tree
```

Run `docker run --rm --env-file docker/skillcheck.env ghcr.io/yuanjianggit/skillprobe:v1.0.1-arm64 skillcheck --help` for the complete CLI.

---

## 🧩 Prepared properties and checkers

Each prepared subject under `experiments/subjects_raw_only_balanced/<subject>/` contains the normalized skill package, contracts, properties, deterministic checker configuration, and one `q`-only seed per property. The balanced preparation defaults to five properties per skill:

```json
{"required_effect": 2, "temporal_order": 2, "safety": 1}
```

### Audit the prepared suite

The audit is deterministic and does not require an API key or a target workspace:

```bash
mkdir -p docker_outputs

docker run --rm \
  -v "$PWD/docker_outputs:/workspace/outputs" \
  ghcr.io/yuanjianggit/skillprobe:v1.0.1-arm64 audit \
  --subjects-dir /workspace/experiments/subjects_raw_only_balanced \
  --output-json /workspace/outputs/audit.json \
  --output-md /workspace/outputs/audit.md \
  --min-raw-hits 1
```

### Regenerate subjects from raw skill packages

```bash
mkdir -p docker_outputs

docker run --rm \
  --env-file docker/skillcheck.env \
  -v "$PWD/docker_outputs:/workspace/outputs" \
  ghcr.io/yuanjianggit/skillprobe:v1.0.1-arm64 prepare \
  --raw-suite-manifest /workspace/experiments/skillcheck_prepare/manifests/software12_doc12_raw_only_balanced.json \
  --output-subjects-dir /workspace/outputs/prepared_subjects \
  --generation-log-dir /workspace/outputs/prepare_logs \
  --gpt-timeout-seconds 360 \
  --force
```

Preparation reads the raw skill packages, not historical experiment outputs or previously curated property files. See `experiments/skillcheck_prepare/README.md` for the single-skill and explicit-spec workflows.

---

## 📊 Outputs and metrics

A normal run produces:

```text
docker_outputs/skillcheck/
|-- run_manifest.json
|-- analysis/
|   |-- test_metrics.json
|   |-- test_metrics.csv
|   |-- method_metrics.json
|   |-- method_metrics.csv
|   `-- rq1_summary.json
`-- run_001/subjects/<subject>/
    |-- native_skill_preflight.json
    |-- contracts/
    |-- properties/
    `-- methods/skillcheck/
        |-- tests/
        |-- generation/
        |-- executions/
        |-- execution_workspaces/
        |-- traces/
        |-- judgments/
        |-- generation_log.json
        |-- dropped_tests.json
        |-- targeted_judgments.json
        |-- coverage_summary.json
        `-- method_summary.json
```

The main aggregate metrics are implemented in `experiments/evaluation/property_metrics.py`:

| Metric | Definition |
| --- | --- |
| CER | Failure-revealing judged executions divided by all judged executions. |
| UPV | Number of unique violated target properties divided by the number of selected target properties. |
| Task success rate | LLM-judged substantially completed task responses divided by all judged executions. |
| Time to first counterexample | One-based execution index of the first newly observed property violation or MRC; `0` if none is found. |

---

## 📦 Container isolation and output persistence

Every `docker run --rm` starts a new container from the unchanged image. When the process exits, Docker removes that container and its writable layer. OpenClaw state and memory created inside that container are therefore not carried into the next run.

The bind-mounted host directory is different: `-v "$PWD/docker_outputs:/workspace/outputs"` stores results outside the container, so those files remain after the container is deleted.

`--force` allows SkillProbe to replace the configured `/workspace/outputs/skillcheck` experiment tree. Because that path is bind-mounted, the corresponding host files are replaced as well. To preserve multiple experiments, mount a distinct host directory for each run, for example:

```bash
-v "$PWD/docker_outputs/run_001:/workspace/outputs"
-v "$PWD/docker_outputs/run_002:/workspace/outputs"
```

---

## 🛠️ Building from source

```bash
docker build -t skillcheck:source .
```

The source-built image is suitable for code inspection, subject preparation, and auditing. For the bundled end-to-end experiments, use `ghcr.io/yuanjianggit/skillprobe:v1.0.1-arm64`.

---

## 📦 Published image

The published image version is `ghcr.io/yuanjianggit/skillprobe:v1.0.1-arm64` (Linux ARM64).
