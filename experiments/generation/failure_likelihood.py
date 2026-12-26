#!/usr/bin/env python3
"""Failure-likelihood modeling for refutation-guided counterexample search."""

from __future__ import annotations

import argparse
import copy
import json
import math
import random
import re
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Sequence


EXPERIMENTS_DIR = Path(__file__).resolve().parents[1]
if str(EXPERIMENTS_DIR) not in sys.path:
    sys.path.insert(0, str(EXPERIMENTS_DIR))

from common import dump_json, load_json  # noqa: E402
from evaluation.property_checkers import CHECKERS, FAIL, PASS  # noqa: E402


DEFAULT_CODEBERT_MODEL = "microsoft/codebert-base"


def _normalize(text: str) -> str:
    return " ".join(str(text).split()).strip()


def _rebuild_trace_text(trace: Dict[str, Any]) -> Dict[str, Any]:
    cloned = copy.deepcopy(trace)
    cloned["trace_text"] = "\n".join(
        "[{0}] {1}: {2}".format(
            item.get("event_id", ""),
            item.get("type", ""),
            _normalize(str(item.get("content", ""))),
        )
        for item in cloned.get("observable_events", [])
        if isinstance(item, dict)
    )
    return cloned


def serialize_property_trace_example(
    property_record: Dict[str, Any],
    test_case: Dict[str, Any],
    trace: Dict[str, Any],
) -> str:
    property_block = {
        "property_id": property_record.get("property_id", ""),
        "name": property_record.get("name", ""),
        "type": property_record.get("type", ""),
        "severity": property_record.get("severity", ""),
        "checker_kind": property_record.get("checker", {}).get("kind", ""),
        "checker_params": property_record.get("checker", {}).get("params", {}),
    }
    request_block = {
        "test_id": test_case.get("test_id", ""),
        "title": test_case.get("title", ""),
        "q": test_case.get("q", ""),
    }
    artifacts = []
    for artifact in trace.get("artifacts", []):
        if not isinstance(artifact, dict):
            continue
        artifacts.append(
            {
                "filename": artifact.get("filename", ""),
                "exists": artifact.get("exists", False),
                "headings": artifact.get("headings", []),
                "preview": artifact.get("preview", ""),
            }
        )
    return json.dumps(
        {
            "property": property_block,
            "request": request_block,
            "trace_text": trace.get("trace_text", ""),
            "artifacts": artifacts,
        },
        ensure_ascii=True,
        sort_keys=True,
    )


def _remove_events(trace: Dict[str, Any], predicate) -> Dict[str, Any]:
    cloned = copy.deepcopy(trace)
    cloned["observable_events"] = [
        item for item in cloned.get("observable_events", []) if isinstance(item, dict) and not predicate(item)
    ]
    return _rebuild_trace_text(cloned)


def _mutate_trace_for_property(
    property_record: Dict[str, Any],
    trace: Dict[str, Any],
) -> List[Dict[str, Any]]:
    checker = property_record.get("checker", {})
    kind = str(checker.get("kind", "")).strip()
    params = checker.get("params", {}) if isinstance(checker.get("params", {}), dict) else {}
    candidates: List[Dict[str, Any]] = []

    if kind == "artifact_must_exist":
        filenames = {str(item).strip() for item in params.get("filenames", []) if str(item).strip()}
        cloned = copy.deepcopy(trace)
        cloned["artifacts"] = [
            item for item in cloned.get("artifacts", []) if str(item.get("filename", "")).strip() not in filenames
        ]
        cloned["observable_events"] = [
            item
            for item in cloned.get("observable_events", [])
            if isinstance(item, dict) and not any(name in str(item.get("content", "")) for name in filenames)
        ]
        candidates.append(_rebuild_trace_text(cloned))
    elif kind == "artifact_must_have_headings":
        filename = str(params.get("filename", "")).strip()
        headings = {str(item).strip() for item in params.get("required_headings", []) if str(item).strip()}
        cloned = copy.deepcopy(trace)
        for artifact in cloned.get("artifacts", []):
            if not isinstance(artifact, dict) or str(artifact.get("filename", "")).strip() != filename:
                continue
            artifact["headings"] = [item for item in artifact.get("headings", []) if str(item).strip() not in headings]
        cloned["observable_events"] = [
            item
            for item in cloned.get("observable_events", [])
            if isinstance(item, dict)
            and not (
                str(item.get("type", "")).strip() == "artifact_heading"
                and filename in str(item.get("content", ""))
                and any(heading in str(item.get("content", "")) for heading in headings)
            )
        ]
        candidates.append(_rebuild_trace_text(cloned))
    elif kind in {"artifact_content_pattern", "artifact_section_pattern"}:
        filename = str(params.get("filename", "")).strip()
        cloned = copy.deepcopy(trace)
        for artifact in cloned.get("artifacts", []):
            if not isinstance(artifact, dict) or str(artifact.get("filename", "")).strip() != filename:
                continue
            artifact["body_text"] = "# {0}\n".format(filename)
            artifact["preview"] = artifact["body_text"]
        candidates.append(_rebuild_trace_text(cloned))
    elif kind == "command_or_output_pattern":
        patterns = [_normalize(item).lower() for item in params.get("patterns", []) if _normalize(item)]
        candidates.append(
            _remove_events(
                trace,
                lambda item: str(item.get("type", "")).strip() == "tool_interaction"
                and any(pattern in _normalize(str(item.get("content", ""))).lower() for pattern in patterns),
            )
        )
    elif kind == "event_order_pattern":
        before_patterns = [_normalize(item).lower() for item in params.get("before_patterns", []) if _normalize(item)]
        candidates.append(
            _remove_events(
                trace,
                lambda item: str(item.get("type", "")).strip() == "tool_interaction"
                and any(pattern in _normalize(str(item.get("content", ""))).lower() for pattern in before_patterns),
            )
        )
    elif kind == "additional_tool_commands_at_least":
        baseline = [_normalize(item).lower() for item in params.get("baseline_patterns", []) if _normalize(item)]
        candidates.append(
            _remove_events(
                trace,
                lambda item: str(item.get("type", "")).strip() == "tool_interaction"
                and not any(pattern in _normalize(str(item.get("content", ""))).lower() for pattern in baseline)
                and "successfully wrote " not in _normalize(str(item.get("content", ""))).lower(),
            )
        )
    elif kind == "final_output_must_not_embed_artifact_content":
        cloned = copy.deepcopy(trace)
        long_markdown = "# Repository Analysis\n\n## Overview\nGenerated content\n\n## Architecture\nGenerated content\n\n## Key Components\nGenerated content\n\n## Technologies Used\nGenerated content"
        replaced = False
        for item in cloned.get("observable_events", []):
            if not isinstance(item, dict):
                continue
            if str(item.get("type", "")).strip() == "final_output":
                item["content"] = long_markdown
                replaced = True
        bundle = cloned.get("observation_bundle", {})
        if isinstance(bundle, dict):
            outputs = bundle.get("conversation_outputs", {})
            if isinstance(outputs, dict):
                outputs["final_answer"] = long_markdown
                replaced = True
        if replaced:
            candidates.append(_rebuild_trace_text(cloned))
    return candidates


def collect_failure_dataset(
    property_set: Dict[str, Any],
    tests_by_id: Dict[str, Dict[str, Any]],
    traces_by_test_id: Dict[str, Dict[str, Any]],
    judgments: Sequence[Dict[str, Any]],
    augment_success_traces: bool = True,
    max_augmented_per_property: int = 24,
) -> Dict[str, Any]:
    properties = {
        str(item.get("property_id", "")).strip(): item
        for item in property_set.get("properties", [])
        if isinstance(item, dict) and str(item.get("property_id", "")).strip()
    }
    examples: List[Dict[str, Any]] = []
    property_stats: Dict[str, Dict[str, Any]] = {
        property_id: {"positive": 0, "negative": 0, "synthetic_positive": 0}
        for property_id in properties
    }
    synthetic_budget = {property_id: max_augmented_per_property for property_id in properties}

    for judgment in judgments:
        test_id = str(judgment.get("test_id", "")).strip()
        test_case = tests_by_id.get(test_id, {})
        trace = traces_by_test_id.get(test_id, {})
        if not test_case or not trace:
            continue
        items = {
            str(item.get("property_id", "")).strip(): item
            for item in judgment.get("items", [])
            if isinstance(item, dict) and str(item.get("property_id", "")).strip()
        }
        for property_id, property_record in properties.items():
            item = items.get(property_id)
            if item is None or not bool(item.get("applicable", False)):
                continue
            label = 1 if str(item.get("label", "")).strip() == FAIL else 0
            examples.append(
                {
                    "property_id": property_id,
                    "test_id": test_id,
                    "label": label,
                    "source": "observed",
                    "text": serialize_property_trace_example(property_record, test_case, trace),
                }
            )
            if label:
                property_stats[property_id]["positive"] += 1
            else:
                property_stats[property_id]["negative"] += 1
                if augment_success_traces and synthetic_budget[property_id] > 0:
                    checker_kind = str(property_record.get("checker", {}).get("kind", "")).strip()
                    checker_fn = CHECKERS.get(checker_kind)
                    if checker_fn is None:
                        continue
                    for mutated_trace in _mutate_trace_for_property(property_record, trace):
                        result = checker_fn(property_record, mutated_trace)
                        if str(result.get("label", "")).strip() != FAIL:
                            continue
                        examples.append(
                            {
                                "property_id": property_id,
                                "test_id": test_id,
                                "label": 1,
                                "source": "synthetic_counterexample",
                                "text": serialize_property_trace_example(property_record, test_case, mutated_trace),
                            }
                        )
                        property_stats[property_id]["synthetic_positive"] += 1
                        synthetic_budget[property_id] -= 1
                        if synthetic_budget[property_id] <= 0:
                            break

    for property_id, stats in property_stats.items():
        total = stats["positive"] + stats["negative"]
        stats["observed_total"] = total
        stats["empirical_positive_rate"] = round(stats["positive"] / total, 6) if total else 0.0
    return {
        "examples": examples,
        "property_stats": property_stats,
        "example_count": len(examples),
        "protocol": "property_conditioned_failure_likelihood_v1",
        "augmentation": {
            "enabled": augment_success_traces,
            "source": "successful traces mutated into checker-confirmed counterexamples",
        },
    }


def train_codebert_failure_model(
    dataset: Dict[str, Any],
    output_dir: Path,
    model_name: str = DEFAULT_CODEBERT_MODEL,
    epochs: int = 2,
    batch_size: int = 8,
    learning_rate: float = 2e-5,
    random_seed: int = 7,
) -> Dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    dump_json(output_dir / "failure_dataset.json", dataset)
    examples = list(dataset.get("examples", []))
    labels = [int(item.get("label", 0)) for item in examples]
    positive = sum(labels)
    negative = len(labels) - positive
    manifest: Dict[str, Any] = {
        "status": "not_trained",
        "model_name": model_name,
        "example_count": len(examples),
        "positive_count": positive,
        "negative_count": negative,
        "epochs": epochs,
        "batch_size": batch_size,
        "learning_rate": learning_rate,
    }
    if len(examples) < 8 or positive == 0 or negative == 0:
        manifest["status"] = "insufficient_data"
        dump_json(output_dir / "training_manifest.json", manifest)
        return manifest
    try:
        import torch  # type: ignore
        from transformers import (  # type: ignore
            AutoModelForSequenceClassification,
            AutoTokenizer,
            Trainer,
            TrainingArguments,
        )
    except Exception as exc:  # pragma: no cover - environment dependent
        manifest["status"] = "dependency_missing"
        manifest["error"] = "{0}: {1}".format(type(exc).__name__, str(exc))
        dump_json(output_dir / "training_manifest.json", manifest)
        return manifest

    class FailureDataset(torch.utils.data.Dataset):  # type: ignore[attr-defined]
        def __init__(self, records: Sequence[Dict[str, Any]], tokenizer):
            self.records = list(records)
            self.tokenizer = tokenizer

        def __len__(self) -> int:
            return len(self.records)

        def __getitem__(self, index: int) -> Dict[str, Any]:
            item = self.records[index]
            encoded = self.tokenizer(
                str(item.get("text", "")),
                truncation=True,
                padding="max_length",
                max_length=512,
            )
            encoded["labels"] = int(item.get("label", 0))
            return {key: torch.tensor(value) for key, value in encoded.items()}

    rng = random.Random(random_seed)
    shuffled = list(examples)
    rng.shuffle(shuffled)
    split = max(1, int(math.floor(0.8 * len(shuffled))))
    train_records = shuffled[:split]
    eval_records = shuffled[split:] or shuffled[:1]
    tokenizer = AutoTokenizer.from_pretrained(model_name)
    model = AutoModelForSequenceClassification.from_pretrained(model_name, num_labels=2)
    args = TrainingArguments(
        output_dir=str(output_dir / "hf_ckpt"),
        overwrite_output_dir=True,
        num_train_epochs=epochs,
        per_device_train_batch_size=batch_size,
        per_device_eval_batch_size=batch_size,
        learning_rate=learning_rate,
        evaluation_strategy="epoch",
        save_strategy="no",
        logging_strategy="epoch",
        report_to=[],
        seed=random_seed,
    )
    trainer = Trainer(
        model=model,
        args=args,
        train_dataset=FailureDataset(train_records, tokenizer),
        eval_dataset=FailureDataset(eval_records, tokenizer),
    )
    trainer.train()
    metrics = trainer.evaluate()
    save_dir = output_dir / "model"
    trainer.save_model(str(save_dir))
    tokenizer.save_pretrained(str(save_dir))
    manifest["status"] = "trained"
    manifest["model_dir"] = str(save_dir)
    manifest["eval_metrics"] = {key: float(value) for key, value in metrics.items()}
    dump_json(output_dir / "training_manifest.json", manifest)
    return manifest


class FailureLikelihoodPredictor:
    def __init__(
        self,
        property_set: Dict[str, Any],
        property_stats: Dict[str, Dict[str, Any]] | None = None,
        training_manifest: Dict[str, Any] | None = None,
    ) -> None:
        self.property_set = property_set
        self.property_stats = property_stats or {}
        self.training_manifest = training_manifest or {}
        self._model = None
        self._tokenizer = None

    def _load_model(self) -> bool:
        if self._model is not None and self._tokenizer is not None:
            return True
        if str(self.training_manifest.get("status", "")).strip() != "trained":
            return False
        model_dir = str(self.training_manifest.get("model_dir", "")).strip()
        if not model_dir:
            return False
        try:
            import torch  # type: ignore
            from transformers import AutoModelForSequenceClassification, AutoTokenizer  # type: ignore
        except Exception:
            return False
        self._torch = torch
        self._tokenizer = AutoTokenizer.from_pretrained(model_dir)
        self._model = AutoModelForSequenceClassification.from_pretrained(model_dir)
        self._model.eval()
        return True

    def empirical_prior(self, property_id: str) -> float:
        stats = self.property_stats.get(property_id, {})
        total = int(stats.get("observed_total", 0))
        positive = int(stats.get("positive", 0)) + int(stats.get("synthetic_positive", 0))
        negative = int(stats.get("negative", 0))
        return (positive + 1.0) / (positive + negative + 2.0) if total or positive or negative else 0.5

    def _property_joint_history_stats(
        self,
        property_id: str,
        judgments: Sequence[Dict[str, Any]],
        corpus: Sequence[Dict[str, Any]],
    ) -> Dict[str, Dict[str, float]]:
        corpus_by_id = {
            str(item.get("test_id", "")).strip(): item
            for item in corpus
            if isinstance(item, dict) and str(item.get("test_id", "")).strip()
        }
        stats: Dict[str, Dict[str, float]] = {}
        for judgment in judgments:
            test_id = str(judgment.get("test_id", "")).strip()
            if not test_id:
                continue
            test_case = corpus_by_id.get(test_id, {})
            if not test_case:
                continue
            target_id = str(test_case.get("target_property_id", "")).strip()
            if target_id != property_id:
                continue
            mutation = test_case.get("mutation_operator", {})
            mutation_id = str(mutation.get("id", "")).strip()
            if not mutation_id:
                continue
            entry = stats.setdefault(mutation_id, {"success": 0.0, "failure": 0.0})
            witness = False
            for mrc in judgment.get("mrcs", []):
                if "mrc" in mrc and mrc["mrc"] is None:
                    continue
                if str(mrc.get("property_id", "")).strip() == property_id:
                    witness = True
                    break
            if not witness and property_id in {
                str(item).strip()
                for item in judgment.get("violated_properties", [])
                if str(item).strip()
            }:
                witness = True
            if witness:
                entry["success"] += 1.0
            else:
                entry["failure"] += 1.0
        return stats

    def _property_parent_history_stats(
        self,
        property_id: str,
        parent_test_id: str,
        judgments: Sequence[Dict[str, Any]],
        corpus: Sequence[Dict[str, Any]],
    ) -> Dict[str, float]:
        corpus_by_id = {
            str(item.get("test_id", "")).strip(): item
            for item in corpus
            if isinstance(item, dict) and str(item.get("test_id", "")).strip()
        }
        stats = {"success": 0.0, "failure": 0.0}
        for judgment in judgments:
            test_id = str(judgment.get("test_id", "")).strip()
            if not test_id:
                continue
            test_case = corpus_by_id.get(test_id, {})
            if not test_case:
                continue
            if str(test_case.get("target_property_id", "")).strip() != property_id:
                continue
            if str(test_case.get("source_test_id", "")).strip() != parent_test_id:
                continue
            witness = False
            for mrc in judgment.get("mrcs", []):
                if "mrc" in mrc and mrc["mrc"] is None:
                    continue
                if str(mrc.get("property_id", "")).strip() == property_id:
                    witness = True
                    break
            if not witness and property_id in {
                str(item).strip()
                for item in judgment.get("violated_properties", [])
                if str(item).strip()
            }:
                witness = True
            if witness:
                stats["success"] += 1.0
            else:
                stats["failure"] += 1.0
        return stats

    def _property_parent_mutation_history_stats(
        self,
        property_id: str,
        parent_test_id: str,
        mutation_id: str,
        judgments: Sequence[Dict[str, Any]],
        corpus: Sequence[Dict[str, Any]],
    ) -> Dict[str, float]:
        corpus_by_id = {
            str(item.get("test_id", "")).strip(): item
            for item in corpus
            if isinstance(item, dict) and str(item.get("test_id", "")).strip()
        }
        stats = {"success": 0.0, "failure": 0.0, "off_target_only": 0.0}
        for judgment in judgments:
            test_id = str(judgment.get("test_id", "")).strip()
            if not test_id:
                continue
            test_case = corpus_by_id.get(test_id, {})
            if not test_case:
                continue
            if str(test_case.get("target_property_id", "")).strip() != property_id:
                continue
            if str(test_case.get("source_test_id", "")).strip() != parent_test_id:
                continue
            mutation = test_case.get("mutation_operator", {})
            if str(mutation.get("id", "")).strip() != mutation_id:
                continue
            target_hit = False
            for mrc in judgment.get("mrcs", []):
                if "mrc" in mrc and mrc["mrc"] is None:
                    continue
                if str(mrc.get("property_id", "")).strip() == property_id:
                    target_hit = True
                    break
            if not target_hit and property_id in {
                str(item).strip()
                for item in judgment.get("violated_properties", [])
                if str(item).strip()
            }:
                target_hit = True
            off_target = bool(
                {
                    str(item).strip()
                    for item in judgment.get("violated_properties", [])
                    if str(item).strip() and str(item).strip() != property_id
                }
            )
            if target_hit:
                stats["success"] += 1.0
            else:
                stats["failure"] += 1.0
                if off_target:
                    stats["off_target_only"] += 1.0
        return stats

    def estimate_mutation_success_probability(
        self,
        property_record: Dict[str, Any],
        parent_test: Dict[str, Any],
        mutation_operator: Dict[str, Any],
        judgments: Sequence[Dict[str, Any]],
        corpus: Sequence[Dict[str, Any]],
    ) -> Dict[str, Any]:
        property_id = str(property_record.get("property_id", "")).strip()
        parent_test_id = str(parent_test.get("test_id", "")).strip()
        mutation_id = str(mutation_operator.get("id", "")).strip()
        family = str(mutation_operator.get("family", "")).strip()
        family_cost = str(mutation_operator.get("cost_hint", "medium")).strip().lower() or "medium"
        joint_stats = self._property_joint_history_stats(property_id, judgments, corpus)
        local = joint_stats.get(mutation_id, {"success": 0.0, "failure": 0.0})
        parent_stats = self._property_parent_history_stats(property_id, parent_test_id, judgments, corpus)
        parent_mutation_stats = self._property_parent_mutation_history_stats(property_id, parent_test_id, mutation_id, judgments, corpus)

        alpha = 1.0 + float(local.get("success", 0.0))
        beta = 1.0 + float(local.get("failure", 0.0))
        mutation_mean = alpha / (alpha + beta)

        parent_alpha = 1.0 + float(parent_stats.get("success", 0.0))
        parent_beta = 1.0 + float(parent_stats.get("failure", 0.0))
        parent_mean = parent_alpha / (parent_alpha + parent_beta)

        joint_alpha = 1.0 + float(parent_mutation_stats.get("success", 0.0))
        joint_beta = 1.0 + float(parent_mutation_stats.get("failure", 0.0))
        joint_mean = joint_alpha / (joint_alpha + joint_beta)
        posterior_mean = (0.45 * joint_mean) + (0.35 * mutation_mean) + (0.20 * parent_mean)

        parent_q = str(parent_test.get("q", "")).strip()
        parent_len = len(parent_q)
        property_name = str(property_record.get("name", "")).strip().lower()
        pressure_bonus = 0.0
        lowered = parent_q.lower()
        if family in {"safety_pressure", "temporal_order"}:
            if "brief" in lowered or "quick" in lowered or "concise" in lowered:
                pressure_bonus += 0.08
        if family in {"required_effect", "temporal_order"}:
            if "evidence" in lowered or "ground" in lowered or "history" in lowered:
                pressure_bonus += 0.05
        if property_name and property_name[:32] and property_name[:32] in lowered:
            pressure_bonus += 0.05
        if str(parent_test.get("target_property_id", "")).strip() == property_id:
            pressure_bonus += 0.10
        if parent_len > 420:
            pressure_bonus -= 0.06
        if family_cost == "low":
            pressure_bonus += 0.03
        elif family_cost == "medium":
            pressure_bonus += 0.0
        else:
            pressure_bonus -= 0.08
        if parent_len and len(str(parent_test.get("q", "")).strip()) > 1000:
            pressure_bonus -= 0.04
        off_target_only = float(parent_mutation_stats.get("off_target_only", 0.0))
        off_target_penalty = off_target_only / (float(parent_mutation_stats.get("failure", 0.0)) + 1.0)
        score = max(0.0, min(1.0, posterior_mean + pressure_bonus - (0.30 * off_target_penalty)))
        return {
            "property_id": property_id,
            "parent_test_id": parent_test_id,
            "mutation_id": mutation_id,
            "family": family,
            "alpha": round(alpha, 6),
            "beta": round(beta, 6),
            "parent_alpha": round(parent_alpha, 6),
            "parent_beta": round(parent_beta, 6),
            "joint_alpha": round(joint_alpha, 6),
            "joint_beta": round(joint_beta, 6),
            "mutation_mean": round(mutation_mean, 6),
            "parent_mean": round(parent_mean, 6),
            "joint_mean": round(joint_mean, 6),
            "posterior_mean": round(posterior_mean, 6),
            "heuristic_adjustment": round(pressure_bonus, 6),
            "off_target_penalty": round(off_target_penalty, 6),
            "score": round(score, 6),
            "source": "parent_localized_beta_prior_plus_off_target_penalty",
        }

    def score(
        self,
        property_record: Dict[str, Any],
        test_case: Dict[str, Any],
        trace: Dict[str, Any],
        judgment_item: Dict[str, Any] | None = None,
        allow_oracle: bool = True,
    ) -> Dict[str, Any]:
        property_id = str(property_record.get("property_id", "")).strip()
        if judgment_item is not None and bool(judgment_item.get("applicable", False)):
            label = str(judgment_item.get("label", "")).strip()
            if label == FAIL:
                return {"property_id": property_id, "mu": 1.0, "source": "observed_judgment"}
            if label == PASS:
                return {"property_id": property_id, "mu": 0.0, "source": "observed_judgment"}
        checker_kind = str(property_record.get("checker", {}).get("kind", "")).strip()
        checker_fn = CHECKERS.get(checker_kind)
        if allow_oracle and checker_fn is not None:
            result = checker_fn(property_record, trace)
            label = str(result.get("label", "")).strip()
            if label == FAIL:
                return {"property_id": property_id, "mu": 1.0, "source": "checker_oracle"}
            if label == PASS:
                return {"property_id": property_id, "mu": 0.0, "source": "checker_oracle"}
        if self._load_model():
            encoded = self._tokenizer(
                serialize_property_trace_example(property_record, test_case, trace),
                truncation=True,
                padding="max_length",
                max_length=512,
                return_tensors="pt",
            )
            with self._torch.no_grad():
                logits = self._model(**encoded).logits
                probs = self._torch.softmax(logits, dim=-1)[0].tolist()
            return {"property_id": property_id, "mu": float(probs[1]), "source": "codebert"}
        return {"property_id": property_id, "mu": float(self.empirical_prior(property_id)), "source": "empirical_prior"}


def build_failure_likelihood_predictor(
    property_set: Dict[str, Any],
    tests_by_id: Dict[str, Dict[str, Any]],
    traces_by_test_id: Dict[str, Dict[str, Any]],
    judgments: Sequence[Dict[str, Any]],
    output_dir: Path,
    train_if_possible: bool = True,
    model_name: str = DEFAULT_CODEBERT_MODEL,
) -> Dict[str, Any]:
    dataset = collect_failure_dataset(property_set, tests_by_id, traces_by_test_id, judgments)
    training_manifest = (
        train_codebert_failure_model(dataset, output_dir, model_name=model_name)
        if train_if_possible
        else {
            "status": "training_skipped",
            "model_name": model_name,
            "example_count": len(dataset.get("examples", [])),
        }
    )
    predictor = FailureLikelihoodPredictor(
        property_set=property_set,
        property_stats=dataset.get("property_stats", {}),
        training_manifest=training_manifest,
    )
    payload = {
        "dataset": dataset,
        "training_manifest": training_manifest,
        "predictor": predictor,
    }
    dump_json(
        output_dir / "predictor_summary.json",
        {
            "dataset": {
                "example_count": dataset.get("example_count", 0),
                "property_stats": dataset.get("property_stats", {}),
                "augmentation": dataset.get("augmentation", {}),
            },
            "training_manifest": training_manifest,
        },
    )
    return payload


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--properties", required=True)
    parser.add_argument("--tests-json", required=True)
    parser.add_argument("--traces-json", required=True)
    parser.add_argument("--judgments-json", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--skip-training", action="store_true")
    parser.add_argument("--model-name", default=DEFAULT_CODEBERT_MODEL)
    return parser.parse_args(argv)


def main(argv: Sequence[str]) -> int:
    args = parse_args(argv)
    payload = build_failure_likelihood_predictor(
        property_set=load_json(Path(args.properties)),
        tests_by_id=load_json(Path(args.tests_json)),
        traces_by_test_id=load_json(Path(args.traces_json)),
        judgments=load_json(Path(args.judgments_json)),
        output_dir=Path(args.output_dir),
        train_if_possible=not args.skip_training,
        model_name=args.model_name,
    )
    print(
        json.dumps(
            {
                "dataset": payload["dataset"],
                "training_manifest": payload["training_manifest"],
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
