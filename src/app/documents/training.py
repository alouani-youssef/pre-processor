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
import json
import shutil
import sys
import tempfile
import time
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import yaml
from sklearn.metrics import f1_score

from app.artifacts import artifact_version_dir, new_model_version
from app.classification.encoder import (
    CachedEncoder,
    Encoder,
    EncoderClassifier,
    SentenceEncoder,
)
from app.core.contracts import LabelDefinition, LanguageCode, UseCase
from app.datasets.validation import validate, validate_split
from app.evaluation.precision import cv_threshold

from .dataset import DocDataset, load_document_dataset
from .labels import DocumentLabelModel, document_encoder, example_fields, label_sets
from .rules import KeywordRules

INTENT = "intent"
_NO_VALUE = "<none>"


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
    """Precision and coverage of emitted values (rules or classifier, never the `unstated`
    value: predicting "not stated" asserts nothing), recall over gold stated values, macro-F1
    with abstentions counted as predictions of the default value, and eval support."""
    predictions = [model.predict(t) for t in texts]
    emitted = [
        (p[0], g)
        for p, g in zip(predictions, gold, strict=True)
        if p and p[2] != "default" and p[0] != model.unstated
    ]
    correct = sum(v == g for v, g in emitted)
    stated = sum(g != model.unstated for g in gold)
    as_values = [p[0] if p else _NO_VALUE for p in predictions]
    return {
        "precision": correct / len(emitted) if emitted else None,
        "recall": correct / stated if stated else None,
        "coverage": len(emitted) / len(texts) if texts else 0.0,
        "macro_f1": float(
            f1_score(list(gold), as_values, labels=list(classes), average="macro", zero_division=0)
        )
        if texts
        else None,
        "support": dict(Counter(gold)),
    }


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
) -> dict[str, Any]:
    cached = CachedEncoder(document_encoder(encoder))
    train_sets, eval_sets = label_sets(train, use_case), label_sets(eval_, use_case)
    # Embed every distinct input once, in large batches, before any classifier asks for it.
    all_texts = [t for sets in (train_sets, eval_sets) for texts, _ in sets.values() for t in texts]
    intents = sorted({e.intent for e in train.examples})
    intent_texts = [example_fields(e)["text"] or "" for e in train.examples]
    if len(intents) >= 2:
        all_texts += intent_texts + [e.text for e in eval_.examples]
    cached.encode(list(dict.fromkeys(all_texts)))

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
    for label in use_case.labels:
        texts, values = train_sets[label.name]
        eval_texts, eval_values = eval_sets[label.name]
        metrics["labels"][label.name] = _train_one(
            label.name,
            texts,
            values,
            eval_texts,
            eval_values,
            cached=cached,
            target=use_case.precision_target,
            rules=_rules(label, use_case_dir),
            unstated=label.unstated,
            classes=label.allowed_values,
            out=out / "labels",
        )
    return metrics


def main(argv: Sequence[str] | None = None) -> int:
    from app.datasets.registry import file_checksum
    from app.use_cases.loader import load_use_case
    from settings import Settings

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
        paths = {s: args.root / lang / f"{s}.yaml" for s in ("train", "eval")}
        missing = [str(p) for p in paths.values() if not p.exists()]
        if missing:
            print(f"{lang}: missing {', '.join(missing)}", file=sys.stderr)
            return 1
        if lang not in encoders:
            print(f"{lang}: no encoder configured", file=sys.stderr)
            return 1
        raw = {s: yaml.safe_load(p.read_text(encoding="utf-8")) for s, p in paths.items()}
        found = [
            *validate(raw["train"], use_case),
            *validate(raw["eval"], use_case),
            *validate_split(raw["train"], raw["eval"]),
        ]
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
            metrics = train_language(
                load_document_dataset(paths["train"]),
                load_document_dataset(paths["eval"]),
                use_case,
                args.root,
                SentenceEncoder(encoders[lang]),
                staging,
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
