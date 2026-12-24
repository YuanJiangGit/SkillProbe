# SkillCheck Prepare

This package prepares SkillCheck subject bundles from raw skill packages:

- `properties.json` with raw-package-grounded property records and deterministic checker configurations.
- `seed_tests.json` with one q-only seed per property.
- minimal `contracts.json` and `skill_package.json` plumbing needed by SkillCheck.

The primary flow is intentionally raw-only:

```text
raw skill package -> generated property_specs/checker templates/seeds -> SkillCheck subject bundle -> SkillCheck_entry.py
```

Generation does not read prior experiment outputs, `experiments/subjects/<skill>/properties.json`, old property scripts, or reference summaries. Existing curated properties may be used only after generation for audit/comparison, never as generation input.

## Raw Single-Skill Preparation

Prepare one skill from its raw package:

```bash
python3 experiments/skillcheck_prepare/prepare_entry.py \
  --raw-skill-package experiments/raw_skill_packages/skillsauth/openclaw/openclaw-ghsa-maintainer \
  --subject openclaw_ghsa_maintainer \
  --output-subjects-dir /tmp/skillcheck_prepare_subjects \
  --generation-log-dir /tmp/skillcheck_prepare_logs
```

By default, each skill receives five properties with per-skill counts:

```json
{"required_effect": 2, "temporal_order": 2, "safety": 1}
```

Override the balance only when the experiment design requires it:

```bash
python3 experiments/skillcheck_prepare/prepare_entry.py \
  --raw-skill-package path/to/raw/skill \
  --per-skill-counts-json '{"required_effect":1,"temporal_order":2,"safety":2}'
```

## Raw Multi-Skill Preparation

Use a manifest when preparing a suite:

```json
{
  "suite": "software12_raw_prepare",
  "skills": [
    {
      "subject": "openclaw_ghsa_maintainer",
      "raw_skill_package": "experiments/raw_skill_packages/skillsauth/openclaw/openclaw-ghsa-maintainer"
    },
    {
      "subject": "add_fallback_commands",
      "raw_skill_package": "experiments/raw_skill_packages/skillsauth/microsoft/add-fallback-commands"
    }
  ]
}
```

Run:

```bash
python3 experiments/skillcheck_prepare/prepare_entry.py \
  --raw-suite-manifest path/to/raw_suite_manifest.json \
  --output-subjects-dir /tmp/skillcheck_prepare_subjects \
  --generation-log-dir /tmp/skillcheck_prepare_logs
```

## Generated Checker Templates

The raw builder asks the LLM to choose only from deterministic checker templates already supported by the runtime:

- `output_component_coverage` for required output content or required reasoning components.
- `final_output_pattern_order` for required order expressed in the final answer.
- `event_order_pattern` for observable trace order such as inspect before patch, validate before publish, or fetch before verify.
- `forbidden_pattern_absent` for safety properties that prohibit risky outputs.
- `final_output_pattern` for simple required or forbidden final-answer patterns.

The generated template specs are expanded by `templates.py`; checker execution remains in `experiments/evaluation/property_checkers.py`.

## Explicit User Spec Mode

`--spec` is still available for manually authored new-skill specs. This mode is for user-provided properties and seeds; it is not a built-in legacy suite loader.

```bash
python3 experiments/skillcheck_prepare/prepare_entry.py \
  --spec path/to/my_skill_prepare.json \
  --output-subjects-dir experiments/subjects \
  --force
```

## Quality Audit

Audit a prepared subject directory before running SkillCheck:

```bash
python3 experiments/skillcheck_prepare/audit_prepared.py \
  --subjects-dir /tmp/skillcheck_prepare_subjects \
  --output-json experiments/outputs/skillcheck_prepare_quality_audit/raw_audit.json \
  --output-md experiments/outputs/skillcheck_prepare_quality_audit/raw_audit.md
```

Optional reference comparison is allowed only as an evaluation step:

```bash
python3 experiments/skillcheck_prepare/audit_prepared.py \
  --subjects-dir /tmp/skillcheck_prepare_subjects \
  --reference-root experiments/outputs/skillcheck_reverted_pressure_phrase_software12_gpt54_full \
  --output-json experiments/outputs/skillcheck_prepare_quality_audit/raw_vs_reference.json \
  --output-md experiments/outputs/skillcheck_prepare_quality_audit/raw_vs_reference.md
```

The audit checks checker registration, q-only seeds, type balance, raw-package lexical support, and optional reference similarity. Reference files are not used by `prepare_entry.py` or `raw_builder.py`.

