"""End-to-end evaluation across language, intent, label, and slot layers (Phase 7)."""

from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from app.classification.model import TextClassifier
from app.artifacts import artifact_version_dir
from app.classification.rating import explicit_rating
from app.classification.training import evaluate_intents, evaluate_labels, is_base
from app.core.contracts import NONE_INTENT, Entity, LanguageCode, ProcessingContext, UseCase
from app.slots.tagger import SlotTagger, TaggedSpan
from app.slots.training import (
    allowed_labels,
    evaluate,
    evaluate_values,
    examples_from,
    gold_values,
)

from .calibration import calibrate_intent_threshold, calibrate_slot_threshold

ExtractFn = Callable[[str, ProcessingContext], list[Entity]]


def _load_yaml(path: Path) -> Any:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _eval_context(raw_example: dict[str, Any], language: LanguageCode) -> ProcessingContext:
    ref = datetime.fromisoformat(raw_example["reference_time"])
    tz = raw_example.get("timezone", "Africa/Casablanca")
    locale = "en_US" if language == "en" else "fr_FR"
    return ProcessingContext(language=language, reference_time=ref, timezone=tz, locale=locale)


def evaluate_language(
    *,
    language: LanguageCode,
    eval_raw: Sequence[dict[str, Any]],
    use_case: UseCase,
    artifacts_dir: Path,
    version: str,
    extract_fn: ExtractFn,
    calibrate: bool = True,
) -> dict[str, Any]:
    """Evaluate intent, label, and slot layers end-to-end for one language."""
    version_dir = artifact_version_dir(artifacts_dir, use_case.name, version)
    cls_dir = version_dir / "classifiers" / language
    intent_clf = TextClassifier.load(cls_dir / "intent.joblib")
    # Label classifiers are optional: training skips them when a use case has no such label.
    policy_path, rating_path = cls_dir / "policy_topic.joblib", cls_dir / "feedback_rating.joblib"
    policy_clf = TextClassifier.load(policy_path) if policy_path.is_file() else None
    rating_clf = TextClassifier.load(rating_path) if rating_path.is_file() else None
    slot_tagger = SlotTagger.load(version_dir / "slots" / language / "model")

    # 1. Intent classification
    dataset = eval_raw["dataset"]

    eval_examples = dataset["examples"]
    texts = [ex["text"] for ex in eval_examples]

    gold_intents = [ex["intent"] for ex in eval_examples]
    best_intents = [intent_clf.predict_proba(t)[0] for t in texts]
    intent_metrics = evaluate_intents(gold_intents, best_intents, use_case.thresholds.intent)

    base_mask = is_base(texts)
    base_gold = [g for g, keep in zip(gold_intents, base_mask, strict=True) if keep]
    base_best = [b for b, keep in zip(best_intents, base_mask, strict=True) if keep]
    intent_base = (
        evaluate_intents(base_gold, base_best, use_case.thresholds.intent) if base_gold else {}
    )

    # 2. Label classification
    labels_report: dict[str, Any] = {}

    policy_ex = [
        ex for ex in eval_examples
        if ex["intent"] == "policy.inquiry"
        and "labels" in ex
    ]
    if policy_ex and policy_clf is not None:
        p_def = next(lb for lb in use_case.labels if lb.name == "policy_topic")
        p_gold = [ex["labels"]["policy_topic"] for ex in policy_ex]
        p_pred = [policy_clf.predict_proba(ex["text"])[0][0] for ex in policy_ex]
        labels_report["policy_topic"] = evaluate_labels(p_gold, p_pred, p_def.allowed_values)

    rating_ex = [
        ex for ex in eval_examples
        if ex["intent"] == "feedback.submit"
        and "labels" in ex
    ]    
    if rating_ex and rating_clf is not None:
        r_def = next(lb for lb in use_case.labels if lb.name == "feedback_rating")
        r_gold = [str(ex["labels"]["feedback_rating"]) for ex in rating_ex]
        r_pred = [
            explicit_rating(ex["text"], language) or rating_clf.predict_proba(ex["text"])[0][0]
            for ex in rating_ex
        ]
        labels_report["feedback_rating"] = evaluate_labels(r_gold, r_pred, r_def.allowed_values)

    # 3. Entity extraction + slot tagging + end-to-end slot resolution
    ctx_cache: dict[int, ProcessingContext] = {}
    header = eval_raw["dataset"]
    shared_context = {
        "reference_time": header["reference_time"],
        "timezone": header.get("reference_timezone", "Africa/Casablanca"),
    }

    def extract_for_examples(text: str) -> list[Entity]:
        # Fall back to the first example's context if text is not matched.
        idx = next((i for i, ex in enumerate(eval_examples) if ex["text"] == text), 0)
        if idx not in ctx_cache:
            ctx_cache[idx] = _eval_context(shared_context, language)
        return extract_fn(text, ctx_cache[idx])

    in_scope_raw = [ex for ex in eval_examples if ex["intent"] != NONE_INTENT]
    # `examples_from` consumes the dataset wrapper and reads `dataset.examples`.
    # Keep the in-scope filter while preserving that input contract.
    labelled_slots = examples_from(
        {"dataset": {"examples": in_scope_raw}}, extract_for_examples
    )
    slot_span_metrics = evaluate(
        slot_tagger, [(ex, intent) for ex, intent, _ in labelled_slots], use_case
    )

    # Pair each in-scope example with its tagged spans for value evaluation & calibration
    tagged_samples: list[
        tuple[str, Sequence[TaggedSpan], Sequence[Entity], ProcessingContext, dict[str, Any]]
    ] = []
    for raw_ex, (slot_ex, intent, _) in zip(in_scope_raw, labelled_slots, strict=True):
        ctx = _eval_context(shared_context, language)
        spans = slot_tagger.tag(
            slot_ex.text, slot_ex.entities, allowed_labels(use_case, intent)
        )
        tagged_samples.append((intent, spans, slot_ex.entities, ctx, raw_ex))

    # Build the raw->(entities, ctx) wrapper expected by evaluate_values
    class _DirectTagger:
        def tag(
            self, text: str, entities: Sequence[Entity], allowed: set[str] | None = None
        ) -> list[TaggedSpan]:
            return slot_tagger.tag(text, entities, allowed)

    value_items = [
        (slot_ex, intent, gold_values(raw_ex))
        for raw_ex, (slot_ex, intent, _) in zip(in_scope_raw, labelled_slots, strict=True)
    ]
    default_ctx = _eval_context(shared_context, language)
    value_metrics = evaluate_values(_DirectTagger(), value_items, use_case, default_ctx)

    result: dict[str, Any] = {
        "language": language,
        "examples": len(eval_examples),
        "intent": intent_metrics,
        "intent_base": intent_base,
        "labels": labels_report,
        "slots_span": slot_span_metrics,
        "slots_value": value_metrics,
    }

    if calibrate:
        intent_cal = calibrate_intent_threshold(gold_intents, best_intents)
        slot_cal = calibrate_slot_threshold(tagged_samples, use_case)
        result["calibration"] = {
            "intent_threshold": intent_cal,
            "slot_threshold": slot_cal,
        }

    return result


def evaluate_all(
    *,
    use_case: UseCase,
    artifacts_dir: Path,
    version: str,
    eval_paths: dict[LanguageCode, Path],
    extract_fn: ExtractFn,
    calibrate: bool = True,
) -> dict[str, Any]:
    """Run end-to-end evaluation across all configured languages."""
    per_language: dict[str, Any] = {}
    for lang, path in eval_paths.items():
        raw = _load_yaml(path)
        per_language[lang] = evaluate_language(
            language=lang,
            eval_raw=raw,
            use_case=use_case,
            artifacts_dir=artifacts_dir,
            version=version,
            extract_fn=extract_fn,
            calibrate=calibrate,
        )

    recommended_thresholds = {
        "language": use_case.thresholds.language,
        "intent": use_case.thresholds.intent,
        "slot": use_case.thresholds.slot,
    }
    if calibrate and per_language:
        intent_ths = [
            m["calibration"]["intent_threshold"]["best_threshold"]
            for m in per_language.values()
            if "calibration" in m
        ]
        slot_ths = [
            m["calibration"]["slot_threshold"]["best_threshold"]
            for m in per_language.values()
            if "calibration" in m
        ]
        if intent_ths:
            recommended_thresholds["intent"] = round(sum(intent_ths) / len(intent_ths), 2)
        if slot_ths:
            recommended_thresholds["slot"] = round(sum(slot_ths) / len(slot_ths), 2)

    return {
        "use_case": use_case.name,
        "ontology_version": use_case.version,
        "languages": per_language,
        "recommended_thresholds": recommended_thresholds,
    }
