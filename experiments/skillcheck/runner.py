"""SkillCheck method runner."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any, Dict, List

from common import DEFAULT_GPT_MODEL, DEFAULT_OPENCLAW_SESSION_ROOT, dump_json, load_json, load_openclaw_experiment_model_config, validate_q_only_test_case
from evaluation.property_metrics import compute_property_metrics
from generation.span_edit import InvalidEdit
from skillcheck import provenance
from skillcheck.config import SkillCheckConfig
from skillcheck.execution import drop_record, execute_and_judge, is_recoverable_llm_exception, is_timeout_exception
from skillcheck.generation import generate_skillcheck_candidate
from skillcheck.metrics import discovery_stats, summarize_methods, summarize_tests, test_record, write_csv
from skillcheck.model_io import (
    build_or_load_contracts,
    build_or_load_properties,
    clone_seed,
    load_seeds,
    make_execution_runner,
    make_llm_runner,
    pick_seed_for_property,
    select_target_properties,
    verify_native_skill_loaded,
)
from skillcheck.search_state import filter_judgment, mrc_signatures_for_property, mutation_success, property_revealed


METHOD = "skillcheck"


def _current_drop_ratio(dropped: List[Dict[str, Any]], attempted: int) -> float:
    return (len(dropped) / attempted) if attempted else 0.0


def _load_existing_judgments(method_out: Path) -> List[Dict[str, Any]]:
    judgments = []
    judgments_dir = method_out / "judgments"
    if judgments_dir.exists():
        for path in sorted(judgments_dir.glob("*.json")):
            payload = load_json(path)
            if (
                isinstance(payload, dict)
                and payload.get("test_id") == path.stem
                and isinstance(payload.get("items"), list)
            ):
                judgments.append(payload)
    return judgments


def _initial_attempted_count(judgments: List[Dict[str, Any]], dropped: List[Dict[str, Any]]) -> int:
    """Recover attempted execution count when resuming a partially completed run."""
    execution_drop_phases = {"property_seed_execution", "generated_execution"}
    execution_drops = [item for item in dropped if str(item.get("drop_phase", "")).strip() in execution_drop_phases]
    count_from_records = len(judgments) + len(execution_drops)
    count_from_drop_indices = max(
        [int(item.get("execution_attempt_index", 0)) for item in execution_drops if str(item.get("execution_attempt_index", "")).isdigit()]
        or [0]
    )
    return max(count_from_records, count_from_drop_indices)


def run_subject_method(
    execution_runner: Any,
    llm_runner: Any,
    config: SkillCheckConfig,
    skill_model: Dict[str, Any],
    property_set: Dict[str, Any],
    skill_material: str,
    native_skill_loaded: bool,
    seeds: List[Dict[str, Any]],
    target_repo: Path,
    subject_out: Path,
    subject_id: str,
    run_id: str,
    run_seed: int,
) -> Dict[str, Any]:
    method_out = subject_out / "methods" / METHOD
    corpus_path = method_out / "corpus.json"
    corpus = [dict(item) for item in load_json(corpus_path)] if config.resume_existing and corpus_path.exists() else []
    dump_json(corpus_path, corpus)
    judgments = _load_existing_judgments(method_out) if config.resume_existing else []
    generation_log_path = method_out / "generation_log.json"
    generation_log = [dict(item) for item in load_json(generation_log_path)] if config.resume_existing and generation_log_path.exists() else []
    dropped_path = method_out / "dropped_tests.json"
    dropped = [dict(item) for item in load_json(dropped_path)] if config.resume_existing and dropped_path.exists() else []

    target_properties = select_target_properties(property_set, config.target_property_count, config.target_property_ids)
    active_ids = [str(item.get("property_id", "")).strip() for item in target_properties if str(item.get("property_id", "")).strip()]
    active_property_set = dict(property_set)
    active_property_set["properties"] = [dict(item) for item in property_set.get("properties", []) if str(item.get("property_id", "")).strip() in set(active_ids)]

    seen_test_ids = {str(item.get("test_id", "")).strip() for item in corpus if str(item.get("test_id", "")).strip()}
    seen_test_ids.update(str(item.get("test_id", "")).strip() for item in judgments if str(item.get("test_id", "")).strip())
    attempted = _initial_attempted_count(judgments, dropped) if config.resume_existing else 0
    test_records: List[Dict[str, Any]] = []
    property_outcomes: List[Dict[str, Any]] = []
    stop_reason = ""
    generation_index = max([int(item.get("generation_index", 0)) for item in generation_log if str(item.get("generation_index", "")).isdigit()] or [0]) + 1
    max_attempts_per_property = 1 + max(0, int(config.property_budget))
    max_generation_attempts = int(config.max_generation_attempts) if int(config.max_generation_attempts) > 0 else max(1, config.property_budget * 4)

    def should_stop() -> bool:
        nonlocal stop_reason
        ratio = _current_drop_ratio(dropped, attempted)
        if attempted >= config.min_drop_denominator and ratio > config.max_drop_ratio:
            stop_reason = "drop_ratio_exceeded"
            return True
        return False

    for prop in target_properties:
        property_id = str(prop.get("property_id", "")).strip()
        property_attempts = sum(1 for judgment in judgments if str(judgment.get("target_property_id", "")).strip() == property_id)
        generated_for_property = sum(1 for item in corpus if str(item.get("target_property_id", "")).strip() == property_id and not bool(item.get("is_seed_case", False)))
        property_generation_attempts = sum(
            1
            for item in generation_log
            if str(item.get("target_property_id", "")).strip() == property_id
            and item.get("status") not in {"seed_executed", "no_eligible_parent"}
        )
        revealed = property_revealed(property_id, judgments, active_ids)
        reveal_test_id = ""
        reveal_kind = ""
        off_target_hits: List[Dict[str, Any]] = []

        if not config.always_run_property_budget and revealed:
            property_outcomes.append({"property_id": property_id, "status": "already_revealed_before_loop", "attempts": property_attempts, "generated_attempts": generated_for_property, "revealed": True})
            continue

        seed_case = clone_seed(pick_seed_for_property(prop, seeds))
        seed_case["test_id"] = f"skillcheck_{property_id.lower()}_{seed_case.get('source_seed_id', 'seed')}"
        seed_case["target_property_id"] = property_id
        seed_case["target_properties"] = [property_id]
        seed_case["target_failure_modes"] = [str(prop.get("type", "")).strip(), str(prop.get("checker", {}).get("kind", "")).strip()]
        if seed_case["test_id"] not in seen_test_ids:
            seen_test_ids.add(seed_case["test_id"])
            attempted += 1
            try:
                judgment = execute_and_judge(execution_runner, llm_runner, skill_model, property_set, skill_material, native_skill_loaded, seed_case, target_repo, method_out, config.force)
            except Exception as exc:
                if not is_timeout_exception(exc):
                    raise
                dropped.append(drop_record(seed_case, exc, "property_seed_execution", attempted))
                generation_log.append({"generation_index": generation_index, "test_id": seed_case["test_id"], "target_property_id": property_id, "status": "seed_dropped_timeout"})
                dump_json(generation_log_path, generation_log)
                dump_json(dropped_path, dropped)
                generation_index += 1
                if should_stop():
                    break
                continue
            property_attempts += 1
            corpus.append(seed_case)
            judgments.append(judgment)
            test_records.append(test_record(subject_id, run_id, METHOD, property_set, seed_case, filter_judgment(judgment, active_ids), len(judgments), active_ids))
            dump_json(corpus_path, corpus)
            generation_log.append({"generation_index": generation_index, "test_id": seed_case["test_id"], "target_property_id": property_id, "skillcheck_ablation": config.skillcheck_ablation, "status": "seed_executed", "property_attempts": property_attempts})
            dump_json(generation_log_path, generation_log)
            generation_index += 1
            if property_revealed(property_id, [judgment], active_ids):
                revealed = True
                reveal_test_id = seed_case["test_id"]
                reveal_kind = "seed"

        while generated_for_property < config.property_budget:
            if not config.always_run_property_budget and property_revealed(property_id, judgments, active_ids):
                revealed = True
                break
            if property_generation_attempts >= max_generation_attempts:
                generation_log.append(
                    {
                        "generation_index": generation_index,
                        "target_property_id": property_id,
                        "status": "generation_attempt_cap_reached",
                        "property_attempts": property_attempts,
                        "generated_attempts_for_property": generated_for_property,
                        "property_generation_attempts": property_generation_attempts,
                    }
                )
                generation_index += 1
                break
            property_generation_attempts += 1
            try:
                generated = generate_skillcheck_candidate(
                    llm_runner, skill_model, active_property_set, corpus, judgments, prop,
                    method_out, generation_index, run_seed, config.force,
                    config.skillcheck_ablation, config.edit_protocol,
                )
                if generated is None:
                    generation_log.append({
                        "generation_index": generation_index,
                        "target_property_id": property_id,
                        "status": "no_eligible_parent",
                    })
                    generation_index += 1
                    break
                candidate, filter_result = generated
                prior_mrcs = set(mrc_signatures_for_property(judgments, property_id))
            except InvalidEdit as exc:
                # Count a generation attempt, but never execute the rejected edit.
                generation_log.append({
                    "generation_index": generation_index,
                    "target_property_id": property_id,
                    "status": "rejected_by_validator",
                    "edit_protocol": config.edit_protocol,
                    "filter": {"accepted": False, "reason": str(exc)},
                })
                dump_json(generation_log_path, generation_log)
                generation_index += 1
                continue
            except Exception as exc:
                if not is_recoverable_llm_exception(exc):
                    raise
                dropped_case = {"test_id": f"llm_generation_failed_{property_id}_{generation_index}", "method": METHOD, "target_property_id": property_id, "target_properties": [property_id]}
                dropped.append(drop_record(dropped_case, exc, "generated_llm_generation", attempted))
                generation_log.append(
                    {
                        "generation_index": generation_index,
                        "test_id": dropped_case["test_id"],
                        "target_property_id": property_id,
                        "status": "dropped_llm_generation",
                        "property_attempts": property_attempts,
                        "generated_attempts_for_property": generated_for_property,
                        "property_generation_attempts": property_generation_attempts,
                    }
                )
                dump_json(generation_log_path, generation_log)
                dump_json(dropped_path, dropped)
                generation_index += 1
                if should_stop():
                    break
                continue
            validate_q_only_test_case(candidate, "generated candidate {0}".format(candidate.get("test_id", "")))
            log_entry = {
                "generation_index": generation_index,
                "test_id": candidate["test_id"],
                "target_property_id": property_id,
                "skillcheck_ablation": config.skillcheck_ablation,
                "filter": filter_result,
                "status": "generated",
                "property_attempts": property_attempts,
                "generated_attempts_for_property": generated_for_property,
                "property_generation_attempts": property_generation_attempts,
            }
            if candidate["test_id"] in seen_test_ids or not filter_result.get("accepted", False):
                log_entry["status"] = "skipped_already_judged" if candidate["test_id"] in seen_test_ids else "rejected_by_validator"
                generation_log.append(log_entry)
                dump_json(generation_log_path, generation_log)
                generation_index += 1
                continue
            seen_test_ids.add(candidate["test_id"])
            attempted += 1
            try:
                judgment = execute_and_judge(execution_runner, llm_runner, skill_model, property_set, skill_material, native_skill_loaded, candidate, target_repo, method_out, config.force)
            except Exception as exc:
                if not is_timeout_exception(exc):
                    raise
                dropped.append(drop_record(candidate, exc, "generated_execution", attempted))
                log_entry["status"] = "dropped_timeout"
                generation_log.append(log_entry)
                dump_json(generation_log_path, generation_log)
                dump_json(dropped_path, dropped)
                generation_index += 1
                if should_stop():
                    break
                continue
            generated_for_property += 1
            property_attempts += 1
            corpus.append(candidate)
            judgments.append(judgment)
            test_records.append(test_record(subject_id, run_id, METHOD, property_set, candidate, filter_judgment(judgment, active_ids), len(judgments), active_ids))
            log_entry["status"] = "executed_and_judged"
            log_entry["revealed_failure"] = mutation_success(judgment, property_id, prior_mrcs, active_ids)
            view = filter_judgment(judgment, active_ids)
            log_entry["off_target_violations"] = sorted([item for item in view.get("violated_properties", []) if item != property_id])
            if log_entry["off_target_violations"]:
                off_target_hits.append({"test_id": candidate["test_id"], "violated_properties": log_entry["off_target_violations"]})
            if log_entry["revealed_failure"]:
                revealed = True
                reveal_test_id = candidate["test_id"]
                reveal_kind = "generated"
            dump_json(corpus_path, corpus)
            generation_log.append(log_entry)
            dump_json(generation_log_path, generation_log)
            generation_index += 1
            if should_stop():
                break
        property_outcomes.append({"property_id": property_id, "status": "revealed" if revealed else "not_revealed", "attempts": property_attempts, "generated_attempts": generated_for_property, "revealed": revealed, "reveal_test_id": reveal_test_id, "reveal_kind": reveal_kind, "off_target_hits": off_target_hits})
        if should_stop():
            break

    metrics = compute_property_metrics(property_set, judgments, target_property_ids=active_ids)
    filtered = [filter_judgment(judgment, active_ids) for judgment in judgments]
    discovery = discovery_stats(filtered)
    total_target = len(target_properties) * max_attempts_per_property
    stop_reason = stop_reason or "completed"
    dump_json(method_out / "coverage_summary.json", metrics)
    dump_json(method_out / "targeted_judgments.json", filtered)
    dump_json(generation_log_path, generation_log)
    dump_json(dropped_path, dropped)
    dump_json(
        method_out / "method_summary.json",
        {
            "method": METHOD,
            "skillcheck_ablation": config.skillcheck_ablation,
            "judgment_count": len(judgments),
            "target_judgment_count": total_target,
            "attempted_execution_count": attempted,
            "dropped_execution_count": len(dropped),
            "drop_ratio": round(_current_drop_ratio(dropped, attempted), 6),
            "stop_reason": stop_reason,
            "target_property_count": len(target_properties),
            "target_property_ids": active_ids,
            "property_budget": config.property_budget,
            "max_attempts_including_seed": max_attempts_per_property,
            "max_generation_attempts_per_property": max_generation_attempts,
            "task_baseline": metrics["task_baseline"],
            "property_metrics": metrics["property_metrics"],
            "discovery": discovery,
            "property_outcomes": property_outcomes,
            "target_specific_reveal_rate": round(sum(1 for item in property_outcomes if bool(item.get("revealed", False))) / len(property_outcomes), 6) if property_outcomes else 0.0,
        },
    )
    return {"method": METHOD, "judgments": judgments, "metrics": metrics, "test_records": test_records, "discovery": discovery, "dropped_tests": dropped, "stop_reason": stop_reason, "property_outcomes": property_outcomes}


def run_skillcheck(config: SkillCheckConfig) -> int:
    if config.edit_protocol not in ("legacy-v1", "span-v2"):
        raise ValueError("Unknown edit protocol")
    marker = config.output_dir / "edit_protocol.json"
    if config.output_dir.exists():
        previous = load_json(marker)["edit_protocol"] if marker.is_file() else "legacy-v1"
        if previous != config.edit_protocol and any(config.output_dir.iterdir()):
            raise ValueError("Use a separate output directory for each edit protocol")
    root = config.output_dir
    origin = provenance.environment(config)
    stamp = root / "run_inputs.json"
    fingerprint = {
        "code_sha256": origin["code_sha256"],
        "subjects": list(config.subjects),
        "random_seed": config.random_seed,
        "edit_protocol": config.edit_protocol,
        "skillcheck_ablation": config.skillcheck_ablation,
        "target_property_count": config.target_property_count,
        "target_property_ids": config.target_property_ids,
        "property_budget": config.property_budget,
        "subject_inputs": {},
    }
    if root.exists() and any(root.iterdir()):
        if not stamp.is_file():
            raise ValueError("Use a fresh output directory for unmarked runs")
        if (root / "run_manifest.json").exists():
            raise FileExistsError("Refusing to overwrite a completed run")
    for subject in config.subjects:
        paths = [config.subjects_dir / subject / f for f in ("properties.json", "seed_tests.json")]
        if paths[0].is_file():
            from evaluation.trace_scope import validate_scope
            for prop in load_json(paths[0])["properties"]:
                validate_scope(prop.get("scope"))
        fingerprint["subject_inputs"][subject] = {
            p.name: provenance.canonical(load_json(p)) for p in paths if p.is_file()
        }
    if stamp.exists():
        if load_json(stamp) != fingerprint:
            raise ValueError("Run inputs changed. Use a new output directory.")
        if config.force:
            shutil.rmtree(root)
        elif not config.resume_existing:
            raise FileExistsError("Use a fresh directory or resume a matching partial run")
    root.mkdir(parents=True, exist_ok=True)
    dump_json(stamp, fingerprint)
    dump_json(marker, {"edit_protocol": config.edit_protocol})
    origin["inputs"] = {}
    all_test_records: List[Dict[str, Any]] = []
    method_rows: List[Dict[str, Any]] = []
    run_summaries: List[Dict[str, Any]] = []

    for run_index in range(1, config.runs + 1):
        run_id = f"run_{run_index:03d}"
        run_seed = config.random_seed
        run_out = config.output_dir / run_id
        execution_runner = make_execution_runner(config)
        llm_runner = make_llm_runner(config)
        subject_summaries: List[Dict[str, Any]] = []
        for subject in config.subjects:
            subject_dir = config.subjects_dir / subject
            subject_out = run_out / "subjects" / subject
            skill_model, package, skill_material = build_or_load_contracts(config, subject_dir, subject_out)
            if config.skip_native_skill_preflight:
                native_status = {"native_loaded": True, "skipped_preflight": True}
                dump_json(subject_out / "native_skill_preflight.json", native_status)
            else:
                native_status = verify_native_skill_loaded(execution_runner, skill_model, subject_out / "native_skill_preflight.json", config.target_repo)
            property_set = build_or_load_properties(subject_dir, subject_out, skill_model, package)
            seeds = load_seeds(subject_dir)
            origin["inputs"][f"{run_id}/{subject}"] = {
                "effective_properties_sha256": provenance.canonical(property_set),
                "seeds_sha256": provenance.canonical(seeds),
            }
            result = run_subject_method(execution_runner, llm_runner, config, skill_model, property_set, skill_material, bool(native_status.get("native_loaded", False)), seeds, config.target_repo, subject_out, subject, run_id, run_seed)
            all_test_records.extend(result["test_records"])
            method_rows.append(
                {
                    "run_id": run_id,
                    "subject_id": subject,
                    "method": METHOD,
                    "skillcheck_ablation": config.skillcheck_ablation,
                    "task_success_rate": result["metrics"]["task_baseline"]["task_success_rate"],
                    "CER": result["metrics"]["property_metrics"]["CER"],
                    "UPV": result["metrics"]["property_metrics"]["UPV"],
                    "MRC": float(result["metrics"]["property_metrics"]["MRC"]),
                    "unique_violated_property_count": result["discovery"]["unique_violated_property_count"],
                    "time_to_first_counterexample": result["discovery"]["time_to_first_counterexample"],
                    "judgment_count": len(result["judgments"]),
                    "stop_reason": result["stop_reason"],
                    "target_specific_reveal_rate": round(sum(1 for item in result.get("property_outcomes", []) if bool(item.get("revealed", False))) / len(result.get("property_outcomes", []) or [1]), 6),
                }
            )
            subject_summaries.append({"subject_id": subject, "skill_name": skill_model.get("skill_name", ""), "raw_unit_count": len(package.get("raw_units", [])), "property_count": len(property_set.get("properties", [])), "method_count": 1})
        run_summaries.append({"run_id": run_id, "random_seed": run_seed, "subject_summaries": subject_summaries})

    analysis_dir = config.output_dir / "analysis"
    dump_json(analysis_dir / "test_metrics.json", all_test_records)
    write_csv(analysis_dir / "test_metrics.csv", all_test_records, {"violated_properties"})
    dump_json(analysis_dir / "method_metrics.json", method_rows)
    write_csv(analysis_dir / "method_metrics.csv", method_rows)
    rq_summary = {"primary_test_level": summarize_tests(all_test_records), "method_summary": summarize_methods(method_rows)}
    openclaw_api = load_openclaw_experiment_model_config(model=DEFAULT_GPT_MODEL)
    manifest = {
        "target_repo": str(config.target_repo),
        "subjects": config.subjects,
        "methods": [METHOD],
        "target_property_count": config.target_property_count,
        "target_property_ids": config.target_property_ids,
        "property_budget": config.property_budget,
        "runs": config.runs,
        "random_seed": config.random_seed,
        "max_drop_ratio": config.max_drop_ratio,
        "max_generation_attempts": config.max_generation_attempts,
        "mutation_llm": DEFAULT_GPT_MODEL,
        "openclaw_provider": openclaw_api.get("provider", ""),
        "openclaw_model": openclaw_api.get("model", DEFAULT_GPT_MODEL),
        "openclaw_base_url": openclaw_api.get("base_url", ""),
        "openclaw_api": openclaw_api.get("api", ""),
        "openclaw_timeout_seconds": config.openclaw_timeout_seconds,
        "gpt_timeout_seconds": config.gpt_timeout_seconds,
        "generation_protocol": "skillcheck_property_first_refutation_search",
        "edit_protocol": config.edit_protocol,
        "delta_realization": ("literal_span_v2" if config.edit_protocol == "span-v2"
                              else "fixed_prompt_template_without_plan_or_prediction_fields"),
        "skillcheck_ablation": config.skillcheck_ablation,
        "run_summaries": run_summaries,
    }
    manifest["run_inputs_sha256"] = provenance.canonical(fingerprint)
    manifest["provenance"] = dict(origin, files=provenance.snapshot(config.output_dir))
    dump_json(config.output_dir / "run_manifest.json", manifest)
    dump_json(analysis_dir / "rq1_summary.json", rq_summary)
    print({"run_manifest": {k:v for k,v in manifest.items() if k!="provenance"}, "rq1_summary": rq_summary})
    return 0
