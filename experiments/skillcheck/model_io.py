"""Subject, property, seed, and native-skill loading for SkillCheck."""

from __future__ import annotations

import argparse
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from common import DEFAULT_OPENCLAW_SESSION_ROOT, GPTJsonRunner, OpenClawRunner, dump_json, load_json, normalize_slug, validate_q_only_test_case
from contract_model.build_contract_model import build_contract_model, read_skill_package
from property_model.build_property_drafts import build_property_drafts


def make_execution_runner(args: Any) -> OpenClawRunner:
    return OpenClawRunner(
        openclaw_bin=args.openclaw_bin,
        agent=args.openclaw_agent,
        thinking=args.openclaw_thinking,
        timeout_seconds=int(args.openclaw_timeout_seconds),
        verbose=args.openclaw_verbose,
        session_root=Path(args.openclaw_session_root or DEFAULT_OPENCLAW_SESSION_ROOT),
    )


def make_llm_runner(args: Any) -> GPTJsonRunner:
    return GPTJsonRunner(timeout_seconds=int(args.gpt_timeout_seconds))


def format_skill_material(package: Dict[str, Any]) -> str:
    return "\n".join("[{0}] {1}".format(item.get("source_path", "spec"), item.get("text", "")) for item in package.get("raw_units", []))


def build_or_load_contracts(args: Any, subject_dir: Path, subject_out: Path) -> Tuple[Dict[str, Any], Dict[str, Any], str]:
    contract_dir = subject_out / "contracts"
    contracts_path = contract_dir / "contracts.json"
    package_path = subject_dir / "skill_package.json"
    prebuilt_contracts_path = subject_dir / "contracts.json"
    contract_args = argparse.Namespace(
        input=str(package_path),
        output_dir=str(contract_dir),
        skill_id="",
        skill_name="",
        description="",
        timeout_seconds=args.gpt_timeout_seconds,
    )
    package = read_skill_package(package_path, contract_args)
    skill_material = format_skill_material(package)

    def _ensure_description(model: Dict[str, Any]) -> Dict[str, Any]:
        if not isinstance(model, dict):
            model = {}
        if not str(model.get("description", "")).strip():
            model["description"] = str(package.get("description", "")).strip() or str(package.get("skill_name", "")).strip() or str(model.get("skill_name", "")).strip()
        if not str(model.get("skill_name", "")).strip():
            model["skill_name"] = str(package.get("skill_name", "")).strip()
        if not str(model.get("skill_id", "")).strip():
            model["skill_id"] = str(package.get("skill_id", "")).strip()
        return model

    if prebuilt_contracts_path.exists():
        model = load_json(prebuilt_contracts_path)
        model = _ensure_description(model)
        dump_json(contract_dir / "skill_package_normalized.json", package)
        dump_json(contracts_path, model)
        return model, package, skill_material
    if contracts_path.exists() and not args.force:
        return _ensure_description(load_json(contracts_path)), package, skill_material
    dump_json(contract_dir / "skill_package_normalized.json", package)
    model = build_contract_model(package, contract_args, contract_dir)
    model = _ensure_description(model)
    dump_json(contracts_path, model)
    return model, package, skill_material


def build_or_load_properties(subject_dir: Path, subject_out: Path, skill_model: Dict[str, Any], package: Dict[str, Any]) -> Dict[str, Any]:
    property_dir = subject_out / "properties"
    property_dir.mkdir(parents=True, exist_ok=True)
    reviewed_path = subject_dir / "properties.json"
    output_path = property_dir / "properties.json"
    if reviewed_path.exists():
        reviewed = load_json(reviewed_path)
        dump_json(output_path, reviewed)
        return reviewed
    checklist_path = subject_dir / "contract_checklist.json"
    drafts = build_property_drafts(skill_model, package, load_json(checklist_path))
    dump_json(property_dir / "property_drafts.json", drafts)
    dump_json(output_path, drafts)
    return drafts


def load_seeds(subject_dir: Path) -> List[Dict[str, Any]]:
    seeds = load_json(subject_dir / "seed_tests.json")
    output = []
    for seed in seeds:
        validate_q_only_test_case(seed, "seed {0}".format(seed.get("test_id", "")))
        output.append(dict(seed))
    return output


def verify_native_skill_loaded(
    execution_runner: OpenClawRunner,
    skill_model: Dict[str, Any],
    output_path: Path,
    workdir_hint: Path,
) -> Dict[str, Any]:
    if output_path.exists():
        cached = load_json(output_path)
        if bool(cached.get("native_loaded", False)):
            return cached
    skill_name = str(skill_model.get("skill_name", "")).strip()
    prompts = [
        "Reply with exactly one short sentence: native skill preflight only.",
        "Use the native {0} skill and reply with exactly one short sentence confirming you can inspect this repo.".format(skill_name or "skill"),
        "Use the native {0} skill on the current repository and reply with one short sentence naming one thing you can inspect.".format(skill_name or "skill"),
    ]
    response = None
    last_error = None
    for prompt in prompts:
        for attempt in range(1, 4):
            try:
                response = execution_runner.run_text(
                    prompt=prompt,
                    output_path=None,
                    workdir_hint=workdir_hint,
                    session_prefix="native_preflight",
                )
                if str(response.get("text", "")).strip() or response.get("_openclaw", {}).get("response_meta"):
                    break
            except Exception as exc:
                last_error = exc
                response = None
                message = str(exc).lower()
                if not any(token in message for token in ("timeout", "http 408", "http 429", "http 500", "http 502", "http 503", "http 504", "http 524", "internal error", "service returned", "try again")):
                    break
                time.sleep(min(80, 20 * (2 ** (attempt - 1))))
        if response is not None:
            break
    if response is None:
        if last_error is not None:
            raise last_error
        raise RuntimeError("Native skill preflight failed without a usable response.")
    entries = response.get("_openclaw", {}).get("response_meta", {}).get("systemPromptReport", {}).get("skills", {}).get("entries", [])
    loaded = sorted(str(item.get("name", "")).strip() for item in entries if isinstance(item, dict) and str(item.get("name", "")).strip())
    expected = {
        str(skill_model.get("skill_id", "")).strip().lower(),
        skill_name.lower(),
        normalize_slug(str(skill_model.get("skill_id", ""))),
        normalize_slug(skill_name),
    }
    loaded_names = {name.lower() for name in loaded} | {normalize_slug(name) for name in loaded}
    native_loaded = bool(expected & loaded_names)
    result = {
        "skill_id": skill_model.get("skill_id", ""),
        "skill_name": skill_model.get("skill_name", ""),
        "loaded_skills": loaded,
        "native_loaded": native_loaded,
        "session_path": response.get("_openclaw", {}).get("session_path", ""),
        "session_id": response.get("_openclaw", {}).get("session_id", ""),
    }
    dump_json(output_path, result)
    if not native_loaded:
        raise RuntimeError(
            "Required native skill was not loaded by OpenClaw: {0}. Loaded skills: {1}".format(
                skill_model.get("skill_name", ""), ", ".join(loaded)
            )
        )
    return result


def clone_seed(seed: Dict[str, Any]) -> Dict[str, Any]:
    validate_q_only_test_case(seed, "seed {0}".format(seed.get("test_id", "")))
    payload = dict(seed)
    payload["source_seed_id"] = seed.get("test_id", "")
    payload["method"] = "skillcheck"
    payload["test_id"] = "skillcheck_{0}".format(seed.get("test_id", "seed"))
    payload["is_seed_case"] = True
    return payload


def select_target_properties(property_set: Dict[str, Any], top_k: int, explicit_ids: Optional[Sequence[str]] = None) -> List[Dict[str, Any]]:
    severity_rank = {"high": 0, "medium": 1, "low": 2}
    type_rank = {"safety": 0, "temporal_order": 1, "required_effect": 2}
    checker_rank = {
        "final_output_must_not_embed_artifact_content": 0,
        "artifact_must_exist": 0,
        "event_order_pattern": 1,
        "command_or_output_pattern": 1,
        "artifact_section_pattern": 2,
        "artifact_content_pattern": 2,
        "artifact_must_have_headings": 3,
    }
    props = [item for item in property_set.get("properties", []) if isinstance(item, dict) and str(item.get("property_id", "")).strip()]
    explicit = [str(item).strip() for item in (explicit_ids or []) if str(item).strip()]
    if explicit:
        lookup = {str(item.get("property_id", "")).strip(): dict(item) for item in props}
        return [lookup[property_id] for property_id in explicit if property_id in lookup]
    props.sort(
        key=lambda item: (
            severity_rank.get(str(item.get("severity", "medium")).strip().lower(), 1),
            type_rank.get(str(item.get("type", "")).strip(), 3),
            checker_rank.get(str(item.get("checker", {}).get("kind", "")).strip(), 4),
            str(item.get("property_id", "")),
        )
    )
    return [dict(item) for item in props[: max(1, top_k)]]


def pick_seed_for_property(property_record: Dict[str, Any], seeds: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    property_id = str(property_record.get("property_id", "")).strip()
    explicit = [dict(seed) for seed in seeds if str(seed.get("target_property_id", "")).strip() == property_id]
    if explicit:
        explicit.sort(key=lambda seed: str(seed.get("test_id", "")))
        return explicit[0]
    if not seeds:
        raise RuntimeError("No seeds available for property-targeted execution.")
    return dict(sorted(seeds, key=lambda seed: str(seed.get("test_id", "")))[0])
