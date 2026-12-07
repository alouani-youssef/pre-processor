"""Train the document labels of a document use case, per language (design:
docs/superpowers/specs/2026-12-04-document-trainer-design.md, step 1).

    uv run python -m app.documents.training --use-case uses_cases/<uc>/def.yaml \
        --root uses_cases/<uc> [--language en|fr|all] [--version V] [--out artifacts]

Writes `<out>/<uc>/<version>/classifiers/<lang>/labels/<label>.joblib` and `metrics.json`.
Each label is a frozen-encoder classifier whose threshold is calibrated on cross-validation
for the use case's `precision_target`; below it the label abstains. Every text is embedded
once per language and shared by all labels and folds.
"""

import argparse
import gc
import json
import logging
import shutil
import sys
import tempfile
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import yaml

# Setup detailed logging for debugging
logger = logging.getLogger(__name__)
logger.setLevel(logging.DEBUG)

from app.artifacts import artifact_version_dir, embeddings_cache_dir, new_model_version
from app.classification.encoder import (
    CachedEncoder,
    Encoder,
    EncoderClassifier,
    PersistentCachedEncoder,
    SentenceEncoder,
)
from app.core.contracts import LabelDefinition, LanguageCode, UseCase
from app.datasets.validation import validate, validate_split
from app.evaluation.documents import score_predictions
from app.evaluation.precision import cv_threshold

from .dataset import DocDataset, load_document_dataset
from .labels import DocumentLabelModel, document_encoder, example_fields, label_sets
from .rules import KeywordRules

INTENT = "intent"


def _profile(stage_name: str):
    """Decorator to profile and log execution time of functions"""
    def decorator(func):
        def wrapper(*args, **kwargs):
            logger.debug(f"[START] {stage_name}")
            start = time.perf_counter()
            try:
                result = func(*args, **kwargs)
                elapsed = time.perf_counter() - start
                logger.info(f"[COMPLETE] {stage_name}: {elapsed:.2f}s")
                return result
            except Exception as e:
                elapsed = time.perf_counter() - start
                logger.error(f"[FAILED] {stage_name}: {elapsed:.2f}s - {e}")
                raise
        return wrapper
    return decorator


def _rules(label: LabelDefinition, use_case_dir: Path) -> KeywordRules | None:
    if label.rules is None:
        return None
    return KeywordRules.from_yaml(use_case_dir / label.rules.file, label.rules.key or label.name)


def _score(
    model: DocumentLabelModel,
    texts: Sequence[str],
    gold: Sequence[str],
    classes: Sequence[str],
) -> dict[str, Any]:
    return score_predictions([model.predict(t) for t in texts], gold, classes, model.unstated)


def _train_one(
    name: str,
    texts: list[str],
    values: list[str],
    eval_texts: list[str],
    eval_values: list[str],
    *,
    cached: CachedEncoder,
    target: float,
    rules: KeywordRules | None,
    unstated: str | None,
    classes: Sequence[str],
    out: Path,
) -> dict[str, Any]:
    started = time.perf_counter()
    if len(set(values)) < 2:
        return {"skipped": "fewer than 2 classes"}
    rules_report = rules.fit(texts, values, target=target) if rules is not None else None
    classifier = EncoderClassifier(cached).fit(texts, values)
    threshold = cv_threshold(
        texts, values, target, factory=lambda: EncoderClassifier(cached), ignore=unstated
    )
    model = DocumentLabelModel(name, classifier, threshold, rules, unstated)
    model.save(out / f"{name}.joblib")
    return {
        "train_examples": len(texts),
        "eval_examples": len(eval_texts),
        "threshold": threshold,
        **_score(model, eval_texts, eval_values, classes),
        "rules": rules_report,
        "seconds": round(time.perf_counter() - started, 2),
    }


def train_language(
    train: DocDataset,
    eval_: DocDataset,
    use_case: UseCase,
    use_case_dir: Path,
    encoder: Encoder,
    out: Path,
    cache_dir: Path | None = None,
) -> dict[str, Any]:
    logger.info(f"[TRAIN] Starting training: {len(use_case.labels)} labels, {len(train.examples)} train + {len(eval_.examples)} eval")

    # Prepare all texts for embedding
    logger.debug("[PREPARE] Building text sets for each label...")
    start = time.perf_counter()
    train_sets, eval_sets = label_sets(train, use_case), label_sets(eval_, use_case)
    all_texts = [t for sets in (train_sets, eval_sets) for texts, _ in sets.values() for t in texts]
    intents = sorted({e.intent for e in train.examples})
    intent_texts = [example_fields(e)["text"] or "" for e in train.examples]
    if len(intents) >= 2:
        all_texts += intent_texts + [e.text for e in eval_.examples]
    unique_texts = list(dict.fromkeys(all_texts))
    logger.info(f"[PREPARE] Built label sets in {time.perf_counter() - start:.2f}s: {len(unique_texts)} unique texts to embed")

    # Encode all texts once (embedding pass) - single pass, most time-consuming
    logger.info(f"[EMBEDDING] Starting embedding pass: {len(unique_texts)} texts through {encoder}")
    doc_encoder = document_encoder(encoder)
    cached = CachedEncoder(doc_encoder)

    start_embed = time.perf_counter()
    cached.encode(unique_texts)
    embed_time = time.perf_counter() - start_embed
    logger.info(f"[EMBEDDING] Complete: {embed_time:.2f}s ({len(unique_texts)/embed_time:.1f} texts/sec)")

    metrics: dict[str, Any] = {"encoder": cached.name, "labels": {}}
    if len(intents) < 2:
        metrics["intent"] = {"fixed": intents[0]} if intents else {"fixed": None}
    else:
        metrics["intent"] = _train_one(
            INTENT,
            intent_texts,
            [e.intent for e in train.examples],
            [e.text for e in eval_.examples],
            [e.intent for e in eval_.examples],
            cached=cached,
            target=use_case.precision_target,
            rules=None,
            unstated=None,
            classes=intents,
            out=out,
        )
    # Train labels in parallel (thread-safe: shared cached encoder, independent LogReg fits)
    def _train_label_task(label: LabelDefinition) -> tuple[str, dict[str, Any]]:
        texts, values = train_sets[label.name]
        eval_texts, eval_values = eval_sets[label.name]
        # Use per-label precision target if specified, else use global target
        target = label.precision_target or use_case.precision_target
        result = _train_one(
            label.name,
            texts,
            values,
            eval_texts,
            eval_values,
            cached=cached,
            target=target,
            rules=_rules(label, use_case_dir),
            unstated=label.unstated,
            classes=label.allowed_values,
            out=out / "labels",
        )
        return label.name, result

    logger.info(f"[LABELS] Training {len(use_case.labels)} labels in parallel (max_workers=7)...")
    start_labels = time.perf_counter()

    with ThreadPoolExecutor(max_workers=7) as executor:
        futures = [executor.submit(_train_label_task, label) for label in use_case.labels]
        for i, future in enumerate(futures, 1):
            label_name, result = future.result()
            label_time = result.get("seconds", 0)
            precision = result.get("precision")
            prec_str = f"{precision:.1%}" if precision is not None else "N/A"
            logger.debug(f"[LABEL {i}/7] {label_name}: {label_time:.2f}s (precision: {prec_str})")
            metrics["labels"][label_name] = result
        # Ensure all threads are completed before proceeding
        executor.shutdown(wait=True)

    labels_time = time.perf_counter() - start_labels
    logger.info(f"[LABELS] All complete: {labels_time:.2f}s")

    # Force garbage collection to clean up encoder resources
    logger.debug("[CLEANUP] Running garbage collection...")
    gc.collect()
    return metrics


def main(argv: Sequence[str] | None = None) -> int:
    from app.datasets.registry import file_checksum
    from app.use_cases.loader import load_use_case
    from settings import Settings

    # Configure logging for this run
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(logging.INFO)
    formatter = logging.Formatter('[%(levelname)s] %(message)s')
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    logger.info("="*70)
    logger.info("🚀 Document Training Pipeline Starting")
    logger.info("="*70)

    parser = argparse.ArgumentParser(prog="python -m app.documents.training")
    parser.add_argument("--use-case", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--language", choices=["en", "fr", "all"], default="all")
    parser.add_argument("--version")
    parser.add_argument("--out", type=Path, default=Path("artifacts"))
    parser.add_argument("--encoders", help='JSON {"en": "<folder>", ...}; default: settings')
    args = parser.parse_args(argv)

    use_case = load_use_case(args.use_case)
    version = args.version or new_model_version()
    encoders: dict[str, Path] = (
        {k: Path(v) for k, v in json.loads(args.encoders).items()}
        if args.encoders
        else dict(Settings().encoders)
    )
    languages: list[LanguageCode] = (
        list(use_case.languages) if args.language == "all" else [args.language]
    )
    loaded: dict[LanguageCode, tuple[dict[str, Path], dict[str, Any]]] = {}
    for lang in languages:  # validate every language before training any
        logger.info(f"[LOAD-{lang.upper()}] Loading and validating datasets...")
        paths = {s: args.root / lang / f"{s}.yaml" for s in ("train", "eval")}
        missing = [str(p) for p in paths.values() if not p.exists()]
        if missing:
            print(f"{lang}: missing {', '.join(missing)}", file=sys.stderr)
            return 1
        if lang not in encoders:
            print(f"{lang}: no encoder configured", file=sys.stderr)
            return 1

        # Data loading - YAML parsing (this is the bottleneck we discovered)
        logger.debug(f"[LOAD-{lang.upper()}] Parsing YAML files...")
        start_yaml = time.perf_counter()
        raw = {s: yaml.safe_load(p.read_text(encoding="utf-8")) for s, p in paths.items()}
        yaml_time = time.perf_counter() - start_yaml
        logger.info(f"[LOAD-{lang.upper()}] YAML parsed in {yaml_time:.2f}s")

        # Validation
        logger.debug(f"[LOAD-{lang.upper()}] Validating datasets...")
        start_val = time.perf_counter()
        found = [
            *validate(raw["train"], use_case),
            *validate(raw["eval"], use_case),
            *validate_split(raw["train"], raw["eval"]),
        ]
        val_time = time.perf_counter() - start_val
        logger.info(f"[LOAD-{lang.upper()}] Validation complete: {val_time:.2f}s")

        errors = [i for i in found if i.severity == "error"]
        if errors:
            print(f"{lang}: {len(errors)} dataset errors", file=sys.stderr)
            return 1
        loaded[lang] = (paths, raw)

    for lang, (paths, raw) in loaded.items():
        target = artifact_version_dir(args.out, use_case.name, version) / "classifiers" / lang
        if target.exists():
            print(f"{lang}: model artifacts already exist for version {version}", file=sys.stderr)
            return 1
        target.parent.mkdir(parents=True, exist_ok=True)
        staging = Path(tempfile.mkdtemp(prefix=f".{lang}-", dir=target.parent))
        try:
            started = time.perf_counter()
            cache_dir = embeddings_cache_dir(args.out)
            metrics = train_language(
                load_document_dataset(paths["train"]),
                load_document_dataset(paths["eval"]),
                use_case,
                args.root,
                SentenceEncoder(encoders[lang]),
                staging,
                cache_dir=cache_dir,
            )
            metrics["seconds"] = round(time.perf_counter() - started, 2)
            metrics["dataset_versions"] = {
                s: {"version": raw[s]["dataset"]["version"], "checksum": file_checksum(p)}
                for s, p in paths.items()
            }
            metrics["use_case"] = {"name": use_case.name, "version": use_case.version}
            metrics["model_version"] = version
            (staging / "metrics.json").write_text(
                json.dumps(metrics, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            staging.rename(target)
        finally:
            if staging.exists():
                shutil.rmtree(staging)
        print(f"{lang}: trained {len(use_case.labels)} labels in {metrics['seconds']}s → {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
